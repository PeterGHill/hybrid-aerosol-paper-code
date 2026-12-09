#!/usr/bin/env python3
"""Run a command under strace and fail if it touches files or hosts it should not.

Usage:  run_traced.py --allow DIR [DIR ...] -- COMMAND [ARG ...]

The command is run under ``strace -f`` tracing file and network system calls.
Afterwards every path argument and every ``connect()`` is checked:

* File access (successful *or* failed attempts) is allowed only inside the
  ``--allow`` folders plus ``/usr /lib /lib64 /proc /sys /dev /selinux /tmp``
  and ``/etc`` except ``/etc/ecmwf``.  Symbolic links are resolved first (at
  analysis time), so a link in /tmp that points into /perm is an offence.
* ``connect()`` (and the destination address of ``sendto``/``sendmsg``) is allowed
  only to loopback / unspecified IP addresses and to AF_UNIX sockets (abstract
  sockets or paths below /run, /var, /tmp, /dev, /proc or an --allow folder).
* Exception: stat/lstat/access/readlink of a *parent folder of an --allow
  folder* (e.g. ``/etc/ecmwf`` for ``/etc/ecmwf/x/work``) is ignored, because
  programs look up every path component before using a path.  Opening or
  listing such a parent folder is still an offence.
* Relative paths are resolved against the traced process's working directory
  (from ``-y`` file descriptor annotations, ``chdir``/``fchdir`` and
  ``clone`` inheritance).  A relative path whose base cannot be determined is
  reported as an offence ("UNRESOLVED").

Exit status: 1 if any offence is found (also if the command itself succeeded);
otherwise the exit status of the command (128+N if killed by signal N);
2 for usage errors or if strace is missing.

Notes
-----
* ``strace`` also traces the process-creation calls (clone, clone3, fork,
  vfork) and fchdir, needed to track working directories; they are not
  reported.
* This is system-call tracing, not a sandbox: the command is not prevented from
  doing anything, offences are only detected and reported.  Calls that are not
  traced (e.g. ``io_uring``, reads through already-open descriptors inherited
  from the caller) are not seen.
"""

import argparse
import ipaddress
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import OrderedDict
from pathlib import Path

STRACE = "/usr/bin/strace"
TRACE_SET = "%file,%network,clone,clone3,fork,vfork,fchdir"

FIXED_ALLOWED = ["/usr", "/lib", "/lib64", "/proc", "/sys", "/dev", "/tmp", "/etc"]
FIXED_DENIED = ["/etc/ecmwf"]          # carved out of /etc
LEXICAL_ONLY = ["/proc", "/sys", "/dev",  # symlinks there (e.g. /proc/self) must not be resolved here
                "/selinux"]               # libselinux probes it (statfs), usually absent
UNIX_SOCKET_OK = ["/run", "/var", "/tmp", "/dev", "/proc"]

# syscall name -> list of (dirfd_arg_index or None, path_arg_index)
_P0 = [(None, 0)]
_AT01 = [(0, 1)]
SYSCALL_PATHS = {
    **{n: _P0 for n in (
        "open", "creat", "stat", "lstat", "stat64", "lstat64", "access", "readlink",
        "chdir", "chroot", "chmod", "chown", "lchown", "chown32", "lchown32",
        "truncate", "truncate64", "mkdir", "rmdir", "unlink", "statfs", "statfs64",
        "execve", "utime", "utimes", "mknod", "umount", "umount2", "swapon",
        "swapoff", "acct", "listxattr", "llistxattr", "getxattr", "lgetxattr",
        "setxattr", "lsetxattr", "removexattr", "lremovexattr", "uselib")},
    **{n: _AT01 for n in (
        "openat", "openat2", "statx", "newfstatat", "fstatat64", "fstatat",
        "faccessat", "faccessat2", "fchmodat", "fchmodat2", "fchownat",
        "readlinkat", "mkdirat", "mknodat", "unlinkat", "utimensat", "futimesat",
        "execveat", "name_to_handle_at")},
    "link": [(None, 0), (None, 1)],
    "rename": [(None, 0), (None, 1)],
    "pivot_root": [(None, 0), (None, 1)],
    "mount": [(None, 0), (None, 1)],
    "symlink": [(None, 1)],             # arg 0 is link *content*, not accessed
    "symlinkat": [(1, 2)],
    "linkat": [(0, 1), (2, 3)],
    "renameat": [(0, 1), (2, 3)],
    "renameat2": [(0, 1), (2, 3)],
    "inotify_add_watch": [(None, 1)],
    "quotactl": [(None, 1)],
}
NETWORK_IGNORE = {
    "socket", "socketpair", "bind", "listen", "accept", "accept4", "getsockname",
    "getpeername", "getsockopt", "setsockopt", "shutdown", "recvfrom", "recvmsg",
    "recvmmsg", "send", "recv",
}
NETWORK_CHECK = {"connect", "sendto", "sendmsg", "sendmmsg"}
CLONE_NAMES = {"clone", "clone3", "fork", "vfork"}
# calls that only look at metadata of a path (used for the ancestor-folder exemption)
METADATA_ONLY = {"stat", "lstat", "stat64", "lstat64", "newfstatat", "fstatat64",
                 "fstatat", "statx", "access", "faccessat", "faccessat2",
                 "readlink", "readlinkat"}


# --------------------------------------------------------------------- parsing
_ESC = {"n": 10, "t": 9, "r": 13, "a": 7, "b": 8, "f": 12, "v": 11,
        "\\": 92, '"': 34, "'": 39}


def decode_c_string(body):
    """Decode the inside of an strace C string literal to ``str``."""
    out = bytearray()
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c != "\\":
            out += c.encode("utf-8")
            i += 1
            continue
        i += 1
        if i >= n:
            break
        c = body[i]
        if c in _ESC:
            out.append(_ESC[c])
            i += 1
        elif c == "x":
            j = i + 1
            while j < n and j < i + 3 and body[j] in "0123456789abcdefABCDEF":
                j += 1
            out.append(int(body[i + 1:j], 16))
            i = j
        elif c in "01234567":
            j = i
            while j < n and j < i + 3 and body[j] in "01234567":
                j += 1
            out.append(int(body[i:j], 8) & 0xFF)
            i = j
        else:
            out += c.encode("utf-8")
            i += 1
    return out.decode("utf-8", "surrogateescape")


def split_args(text):
    """Split the argument list of a strace line at top-level commas.

    ``text`` starts just after the opening parenthesis.  Returns
    ``(args, rest)`` where ``rest`` is the text after the closing parenthesis
    (or '' for an unfinished call).  Arguments are returned as raw strings.
    """
    args, cur = [], []
    depth = 0
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            cur.append(text[i:j + 1])
            i = j + 1
            continue
        if c == "<":
            if text.startswith("<unfinished", i):
                break
            prev = "".join(cur)
            if re.fullmatch(r"\s*(\d+|AT_FDCWD|-?\d+)", prev) or prev.rstrip().endswith("AT_FDCWD"):
                j = i + 1
                while j < n and not (text[j] == ">" and (j + 1 >= n or text[j + 1] in ",)")):
                    j += 1
                cur.append(text[i:j + 1])
                i = j + 1
                continue
        if c in "[{(":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ")":
            if depth == 0:
                args.append("".join(cur).strip())
                return args, text[i + 1:]
            depth -= 1
        elif c == "," and depth == 0:
            args.append("".join(cur).strip())
            cur = []
            i += 1
            continue
        cur.append(c)
        i += 1
    if cur:
        args.append("".join(cur).strip())
    return args, ""


_LINE = re.compile(r"^(?P<name>[A-Za-z_][A-Za-z0-9_]*)\((?P<rest>.*)$", re.S)
_RESUMED = re.compile(r"^<\.\.\. (?P<name>\w+) resumed>")
_FD_ARG = re.compile(r"^(?P<fd>-?\d+|AT_FDCWD)(?:<(?P<path>.*)>)?$", re.S)
_STR_ARG = re.compile(r'^"(?P<body>(?:[^"\\]|\\.)*)"(?:\.\.\.)?$', re.S)
_RESULT = re.compile(r"=\s*(?P<ret>-?\d+|\?|0x[0-9a-f]+)(?:<[^>]*>)?(?:\s+(?P<err>[A-Z][A-Z0-9_]+))?")


def parse_result(rest):
    """Return (ret_int_or_None, errname_or_None) from the text after ')'."""
    m = _RESULT.search(rest)
    if not m:
        return None, None
    try:
        ret = int(m.group("ret"))
    except ValueError:
        ret = None
    return ret, m.group("err")


def fd_base(arg):
    """Directory path from a dirfd argument like ``AT_FDCWD</x>`` or ``3</x>``.

    Returns ``(is_cwd, path_or_None)``.
    """
    m = _FD_ARG.match(arg)
    if not m:
        return False, None
    path = m.group("path")
    if path is not None:
        path = re.sub(r" \(deleted\)$", "", path)
        if not path.startswith("/"):       # socket:[..], pipe:[..], anon_inode:..
            path = None
    return m.group("fd") == "AT_FDCWD", path


# ------------------------------------------------------------------ allowlist
def _under(path, root):
    return path == root or path.startswith(root.rstrip("/") + "/")


class Policy:
    def __init__(self, allow_dirs):
        self.user_lex = [os.path.normpath(os.path.abspath(d)) for d in allow_dirs]
        self.user_real = [os.path.realpath(d) for d in allow_dirs]
        self.fixed_real = [os.path.realpath(d) for d in FIXED_ALLOWED if os.path.exists(d)]
        # Parent folders of the allowed folders: only their metadata may be looked up
        # (stat/lstat/access/readlink), because programs (Python's realpath, the
        # dynamic loader) lstat every component of a path they are about to use.
        self.ancestors = set()
        for d in self.user_lex + self.user_real:
            parent = os.path.dirname(d)
            while True:
                self.ancestors.add(parent)
                if parent == os.path.dirname(parent):
                    break
                parent = os.path.dirname(parent)

    def is_ancestor_lookup(self, syscall, path):
        return syscall in METADATA_ONLY and os.path.normpath(path) in self.ancestors

    def path_allowed(self, path):
        lex = os.path.normpath(path)
        if lex.startswith("//"):
            lex = lex[1:]
        if any(_under(lex, r) for r in LEXICAL_ONLY):
            return True
        real = os.path.realpath(lex)
        if any(_under(real, r) for r in self.user_real):
            return True
        # The decision is made on the real path: a symlink that leaves an allowed
        # folder is an access to wherever it points.
        if any(_under(lex, d) or _under(real, d) for d in FIXED_DENIED):
            return False
        return any(_under(real, r) for r in self.fixed_real)

    def unix_socket_allowed(self, path):
        if path == "" or path.startswith("@") or path.startswith("\0"):
            return True
        lex = os.path.normpath(path)
        real = os.path.realpath(lex)
        roots = UNIX_SOCKET_OK
        if any(_under(lex, r) or _under(real, r) for r in roots):
            return True
        return any(_under(real, r) for r in self.user_real)


def addr_is_local(addr):
    """True for loopback and unspecified (this host) addresses."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_unspecified


_SOCKADDR = re.compile(r"\{sa_family=(?P<fam>AF_\w+)(?P<body>[^}]*)\}")
_IP4 = re.compile(r'sin_addr=inet_addr\("(?P<a>[^"]*)"\)')
_IP6 = re.compile(r'inet_pton\(AF_INET6, "(?P<a>[^"]*)"')
_PORT = re.compile(r"sin6?_port=htons\((?P<p>\d+)\)")
_SUNPATH = re.compile(r'sun_path=(?P<abs>@)?"(?P<p>(?:[^"\\]|\\.)*)"')


# --------------------------------------------------------------- trace analysis
class Finding:
    def __init__(self, kind, target, syscall, result, pid, detail=""):
        self.kind, self.target, self.syscall = kind, target, syscall
        self.result, self.pid, self.detail = result, pid, detail


def analyse_trace_dir(trace_dir, base, start_cwd, root_cmd, policy):
    """Parse the per-process trace files.  Returns (findings, stats)."""
    files = {}
    for name in os.listdir(trace_dir):
        if name.startswith(base + "."):
            suffix = name[len(base) + 1:]
            if suffix.isdigit():
                files[int(suffix)] = os.path.join(trace_dir, name)

    # find parent/child relations first (cheap regex over all files)
    child_re = re.compile(r"^(?:(?:clone3?|fork|vfork)\(.*\)\s+=\s+(\d+)\s*$|<\.\.\. (?:clone3?|fork|vfork) resumed>.*\)\s+=\s+(\d+)\s*$)")
    all_children = set()
    for pid, path in files.items():
        with open(path, errors="surrogateescape") as f:
            for line in f:
                if line.startswith(("clone", "fork", "vfork", "<... clone", "<... fork", "<... vfork")):
                    m = child_re.match(line.rstrip("\n"))
                    if m:
                        all_children.add(int(m.group(1) or m.group(2)))

    start_cwd_for = {}
    for pid, path in files.items():
        if pid in all_children:
            continue
        with open(path, errors="surrogateescape") as f:
            first = f.readline()
        if first.startswith("execve(") and root_cmd and f'"{root_cmd}"' in first:
            start_cwd_for[pid] = start_cwd
        elif not start_cwd_for and len([p for p in files if p not in all_children]) == 1:
            start_cwd_for[pid] = start_cwd
        else:
            start_cwd_for.setdefault(pid, None)

    findings = []
    stats = {"processes": 0, "path_checks": 0, "net_checks": 0, "paths": set(),
             "ancestor_lookups": 0}
    queue = [pid for pid in files if pid not in all_children]
    done = set()
    while queue:
        pid = queue.pop(0)
        if pid in done or pid not in files:
            continue
        done.add(pid)
        stats["processes"] += 1
        cwd = start_cwd_for.get(pid)
        with open(files[pid], errors="surrogateescape") as f:
            for raw in f:
                line = raw.rstrip("\n")
                if not line or line[0] in "+-":      # "+++ exited", "--- SIGCHLD"
                    continue
                rm = _RESUMED.match(line)
                if rm:
                    name = rm.group("name")
                    if name in CLONE_NAMES:
                        ret, _ = parse_result(line)
                        if ret and ret > 0:
                            start_cwd_for[ret] = cwd
                            queue.append(ret)
                    continue
                m = _LINE.match(line)
                if not m:
                    continue
                name = m.group("name")
                args, rest = split_args(m.group("rest"))
                unfinished = "<unfinished ...>" in line
                ret, err = (None, None) if unfinished else parse_result(rest)
                result = "unfinished" if unfinished else (err or ("ok" if ret is not None and ret >= 0 else "?"))

                if name in CLONE_NAMES:
                    if ret and ret > 0:
                        start_cwd_for[ret] = cwd
                        queue.append(ret)
                    continue
                if name == "fchdir":
                    if args and ret == 0:
                        _, p = fd_base(args[0])
                        if p:
                            cwd = os.path.normpath(p)
                    continue
                if name in NETWORK_IGNORE:
                    continue
                if name in NETWORK_CHECK:
                    stats["net_checks"] += 1
                    check_network(name, line, result, pid, policy, findings)
                    continue

                # ---- file-name syscalls
                spec = SYSCALL_PATHS.get(name)
                if spec is None:   # unknown %file call: treat every top-level string as a path
                    spec = [(None, i) for i, a in enumerate(args) if _STR_ARG.match(a)]
                for dirfd_i, path_i in spec:
                    if path_i >= len(args):
                        continue
                    sm = _STR_ARG.match(args[path_i])
                    if not sm:
                        continue
                    p = decode_c_string(sm.group("body"))
                    if p == "":
                        continue       # empty path: refers to the dirfd itself (AT_EMPTY_PATH)
                    stats["path_checks"] += 1
                    resolved, why = resolve(p, args, dirfd_i, cwd)
                    if resolved is None:
                        findings.append(Finding("file", p, name, result, pid,
                                                f"UNRESOLVED relative path ({why})"))
                        continue
                    stats["paths"].add(resolved)
                    if policy.is_ancestor_lookup(name, resolved):
                        stats["ancestor_lookups"] += 1
                        continue
                    if not policy.path_allowed(resolved):
                        findings.append(Finding("file", resolved, name, result, pid,
                                                "" if resolved == p else f"(from {p!r})"))
                if name == "chdir" and ret == 0 and args:
                    sm = _STR_ARG.match(args[0])
                    if sm:
                        resolved, _ = resolve(decode_c_string(sm.group("body")), args, None, cwd)
                        cwd = os.path.normpath(resolved) if resolved else None
    return findings, stats


def resolve(path, args, dirfd_i, cwd):
    """Make ``path`` absolute.  Returns (abs_path_or_None, reason_if_none)."""
    if path.startswith("/"):
        return os.path.normpath(path), ""
    base = None
    if dirfd_i is not None and dirfd_i < len(args):
        is_cwd, base = fd_base(args[dirfd_i])
        if base is None and is_cwd:
            base = cwd
        if base is None:
            return None, f"dirfd {args[dirfd_i]!r} has no path"
    else:
        base = cwd
    if base is None:
        return None, "working directory unknown"
    return os.path.normpath(os.path.join(base, path)), ""


def check_network(name, line, result, pid, policy, findings):
    for sm in _SOCKADDR.finditer(line):
        fam, body = sm.group("fam"), sm.group("body")
        if fam in ("AF_INET", "AF_INET6"):
            am = _IP4.search(body) or _IP6.search(body)
            pm = _PORT.search(body)
            addr = am.group("a") if am else "?"
            port = pm.group("p") if pm else "?"
            if not addr_is_local(addr):
                target = f"[{addr}]:{port}" if fam == "AF_INET6" else f"{addr}:{port}"
                findings.append(Finding("net", target, name, result, pid, fam))
        elif fam == "AF_UNIX":
            um = _SUNPATH.search(body)
            if um:
                p = ("@" if um.group("abs") else "") + decode_c_string(um.group("p"))
                if not policy.unix_socket_allowed(p):
                    findings.append(Finding("net", p, name, result, pid, "AF_UNIX"))
        elif fam in ("AF_NETLINK", "AF_UNSPEC", "AF_PACKET"):
            continue    # kernel / local only
        else:
            findings.append(Finding("net", f"{fam} {body.strip(', ')}", name, result, pid, fam))


# ------------------------------------------------------------------------ main
def split_command_line(argv):
    if "--" not in argv:
        return None, None
    i = argv.index("--")
    return argv[:i], argv[i + 1:]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    own, command = split_command_line(argv)
    parser = argparse.ArgumentParser(
        prog="run_traced.py",
        usage="run_traced.py [--keep-trace] [--list-paths] --allow DIR [DIR ...] -- COMMAND [ARG ...]",
        description=__doc__.split("\n\n")[0])
    parser.add_argument("--allow", nargs="+", default=[], metavar="DIR",
                        help="folders the command may access (in addition to /usr /lib "
                             "/lib64 /proc /sys /dev /selinux /tmp /etc but not /etc/ecmwf)")
    parser.add_argument("--keep-trace", action="store_true",
                        help="keep the raw strace output and print its location")
    parser.add_argument("--list-paths", action="store_true",
                        help="also list every distinct (allowed) path that was accessed")
    if own is None or not command:
        parser.print_usage(sys.stderr)
        print("run_traced.py: error: a command after '--' is required", file=sys.stderr)
        return 2
    args = parser.parse_args(own)

    if not os.access(STRACE, os.X_OK):
        print(f"run_traced.py: {STRACE} not found", file=sys.stderr)
        return 2
    exe = command[0] if "/" in command[0] else shutil.which(command[0])
    if exe is None:
        print(f"run_traced.py: command not found: {command[0]}", file=sys.stderr)
        return 2
    exe = os.path.abspath(exe)
    policy = Policy(args.allow)

    tmp = tempfile.mkdtemp(prefix="run_traced_")
    base = "trace"
    cmd = [STRACE, "-ff", "-qq", "-y", "-s", "4096", "-e", f"trace={TRACE_SET}",
           "-o", os.path.join(tmp, base), "--", exe] + command[1:]
    start_cwd = os.getcwd()
    try:
        proc = subprocess.run(cmd)
        rc = proc.returncode
        if rc < 0:
            rc = 128 - rc
        findings, stats = analyse_trace_dir(tmp, base, start_cwd, exe, policy)
    finally:
        if args.keep_trace:
            print(f"run_traced: raw strace output kept in {tmp}")
        else:
            shutil.rmtree(tmp, ignore_errors=True)

    print("-" * 72)
    print(f"run_traced: command exited with status {rc}")
    print(f"run_traced: {stats['processes']} process(es) traced, "
          f"{stats['path_checks']} path arguments and {stats['net_checks']} network "
          f"calls checked ({stats['ancestor_lookups']} stat/access lookups of parent "
          f"folders of --allow folders ignored)")
    print("run_traced: allowed: " + ", ".join(
        args.allow + ["/usr", "/lib", "/lib64", "/proc", "/sys", "/dev", "/selinux",
                      "/tmp", "/etc (not /etc/ecmwf)"]))
    if args.list_paths:
        for p in sorted(stats["paths"]):
            print("  accessed:", p)

    grouped = OrderedDict()
    for f in findings:
        key = (f.kind, f.target, f.detail.startswith("UNRESOLVED"))
        g = grouped.setdefault(key, {"calls": OrderedDict(), "n": 0, "detail": f.detail})
        g["calls"][(f.syscall, f.result)] = 1
        g["n"] += 1

    files = [(k, g) for k, g in grouped.items() if k[0] == "file"]
    nets = [(k, g) for k, g in grouped.items() if k[0] == "net"]
    if files:
        print(f"FAIL: {len(files)} file path(s) accessed outside the allowlist:")
        for (_, target, _), g in files:
            calls = ", ".join(f"{s}->{r}" for s, r in g["calls"])
            extra = f" {g['detail']}" if g["detail"] else ""
            print(f"  {target}   [{calls}] x{g['n']}{extra}")
    if nets:
        print(f"FAIL: {len(nets)} non-local network address(es) used:")
        for (_, target, _), g in nets:
            calls = ", ".join(f"{s}->{r}" for s, r in g["calls"])
            print(f"  {target}   [{calls}] x{g['n']} {g['detail']}")
    if not findings:
        print("PASS: no file access outside the allowlist and no non-local connection")
        return rc
    return 1


if __name__ == "__main__":
    sys.exit(main())
