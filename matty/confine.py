"""Give up everything a media helper does not need. No Matty or Qt imports.

SELinux separates the packaged helpers from the application. These limits come
on top of it, and also apply in a source checkout or with SELinux disabled.
"""

import ctypes as C
import errno
import os
import resource
import socket
import struct

from .process_security import disable_dumping

_libc = C.CDLL(None, use_errno=True)
# Landlock has the same system call numbers on every architecture.
_CREATE_RULESET, _ADD_RULE, _RESTRICT_SELF = 444, 445, 446
_SOCKETS = 1 << 16  # Connect to a socket that has a path.
_READ_ONLY = 1 << 0 | 1 << 2 | 1 << 3  # Execute, read file, read directory.
_ALLOW = 0x7FFF0000
_REFUSE = 0x00050000 | errno.EPERM
_EQUAL, _MASKED = 4, 7

# Memory, threads, time, open descriptors and read-only files.
_COMMON = """
read readv pread64 preadv write writev pwrite64 pwritev lseek close close_range dup dup2 dup3 fcntl
fstat stat lstat newfstatat statx statfs fstatfs access faccessat faccessat2 readlink readlinkat
getdents getdents64 getcwd ftruncate memfd_create fallocate fadvise64 sendfile copy_file_range
mmap munmap mremap mprotect madvise brk mincore membarrier mlock munlock
futex futex_waitv futex_wait futex_wake get_robust_list set_robust_list rseq set_tid_address
clone3 exit exit_group wait4 waitid gettid getpid getppid
getuid geteuid getgid getegid getgroups getresuid getresgid getrandom uname sysinfo getcpu
getrusage getrlimit prlimit64 times prctl arch_prctl
sched_yield sched_getaffinity sched_getscheduler sched_getparam sched_getattr sched_setattr
sched_setscheduler sched_get_priority_max sched_get_priority_min getpriority setpriority
clock_gettime clock_getres clock_nanosleep nanosleep gettimeofday time
rt_sigaction rt_sigprocmask rt_sigreturn rt_sigtimedwait rt_sigpending sigaltstack restart_syscall tgkill
poll ppoll select pselect6 epoll_create epoll_create1 epoll_ctl epoll_wait epoll_pwait epoll_pwait2
eventfd eventfd2 timerfd_create timerfd_settime timerfd_gettime pipe pipe2
recvmsg sendmsg recvfrom sendto shutdown getsockopt
""".split()
_NETWORK = "bind connect getsockname getpeername setsockopt recvmmsg sendmmsg ioctl".split()
_DATAGRAMS = 0xF, socket.SOCK_DGRAM  # Without the flags for close-on-exec and non-blocking.


class _Compare(C.Structure):
    _fields_ = [("arg", C.c_uint), ("op", C.c_int), ("a", C.c_uint64), ("b", C.c_uint64)]


def _landlock(paths):
    """Read only below these paths. No TCP and no signals or abstract sockets outside."""
    version = _libc.syscall(_CREATE_RULESET, None, C.c_size_t(0), C.c_uint32(1))
    if version < 1:
        return  # Not built into this kernel. The system call filter remains.
    files = (1 << 13) - 1
    if version >= 2:
        files |= 1 << 13
    if version >= 3:
        files |= 1 << 14
    if version >= 5:
        files |= 1 << 15
    if version >= 9:
        files |= _SOCKETS
    allowed = {path: _READ_ONLY if os.path.isdir(path) else 1 << 2 for path in paths}
    _restrict(files, 3 if version >= 4 else 0, 3 if version >= 6 else 0, allowed)


def _restrict(files, network, scopes, allowed):
    rules = struct.pack("QQQ", files, network, scopes)
    ruleset = _libc.syscall(_CREATE_RULESET, rules, C.c_size_t(len(rules)), C.c_uint32(0))
    if ruleset < 0:
        raise OSError(C.get_errno(), "Cannot restrict file access")
    try:
        for path, rights in allowed.items():
            try:
                fd = os.open(path, os.O_PATH | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                rule = struct.pack("=Qi", rights, fd)
                if _libc.syscall(_ADD_RULE, ruleset, 1, rule, C.c_uint32(0)):
                    raise OSError(C.get_errno(), "Cannot restrict file access")
            finally:
                os.close(fd)
        if _libc.syscall(_RESTRICT_SELF, ruleset, C.c_uint32(0)):
            raise OSError(C.get_errno(), "Cannot restrict file access")
    finally:
        os.close(ruleset)


def _no_new_privileges():
    if _libc.prctl(38, C.c_ulong(1), C.c_ulong(0), C.c_ulong(0), C.c_ulong(0)):  # PR_SET_NO_NEW_PRIVS
        raise OSError(C.get_errno(), "Cannot drop privileges")


def limit_sockets(paths):
    """Connect only to these sockets, to sockets below these directories and to Matty's own.

    Also holds for every program started later. False if this kernel cannot do it.
    """
    if _libc.syscall(_CREATE_RULESET, None, C.c_size_t(0), C.c_uint32(1)) < 9:
        return False
    _no_new_privileges()
    _restrict(_SOCKETS, 0, 0, {path: _SOCKETS for path in paths})
    return True


def _seccomp(network, execute):
    """An allowlist. Everything else, including new system calls, is refused."""
    lib = C.CDLL("libseccomp.so.2", use_errno=True)
    lib.seccomp_init.restype = C.c_void_p
    lib.seccomp_init.argtypes = [C.c_uint32]
    lib.seccomp_release.argtypes = lib.seccomp_load.argtypes = [C.c_void_p]
    lib.seccomp_rule_add_array.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_uint, C.c_void_p]
    lib.seccomp_syscall_resolve_name.argtypes = [C.c_char_p]
    rules = lib.seccomp_init(_REFUSE)
    if not rules:
        raise OSError("Cannot restrict system calls")

    def allow(name, *checks):
        number = lib.seccomp_syscall_resolve_name(name.encode())
        if number < 0:
            return  # Unknown on this architecture.
        array = (_Compare * len(checks))(*checks)
        if lib.seccomp_rule_add_array(rules, _ALLOW, number, len(checks), C.byref(array)):
            raise OSError("Cannot restrict system calls")

    try:
        for name in _COMMON + (_NETWORK if network else []) + (["execve", "vfork"] if execute else []):
            if name != "clone3":
                allow(name)
        # The flags of clone3 are in memory a filter cannot read. ENOSYS makes
        # the C library use clone, whose flags are checked below.
        number = lib.seccomp_syscall_resolve_name(b"clone3")
        lib.seccomp_rule_add_array(rules, 0x00050000 | errno.ENOSYS, number, 0, None)
        namespaces = 0x7E020080
        allow("clone", _Compare(0, _MASKED, namespaces, 0))
        writing = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        allow("open", _Compare(1, _MASKED, writing, 0))
        allow("openat", _Compare(2, _MASKED, writing, 0))
        if network:
            for family in (socket.AF_INET, socket.AF_INET6):
                allow("socket", _Compare(0, _EQUAL, family), _Compare(1, _MASKED, *_DATAGRAMS))
            # Only to list this computer's network addresses.
            allow(
                "socket", _Compare(0, _EQUAL, socket.AF_NETLINK), _Compare(2, _EQUAL, socket.NETLINK_ROUTE)
            )
            allow("socketpair", _Compare(0, _EQUAL, socket.AF_UNIX))
        if lib.seccomp_load(rules):
            raise OSError("Cannot restrict system calls")
    finally:
        lib.seccomp_release(rules)


def confine(*, read=(), memory=0, output=0, cpu=0, network=False, execute=False):
    """Restrict this process and anything it starts. There is no way back.

    network allows UDP only.
    """
    if len(os.listdir("/proc/self/task")) != 1:
        raise RuntimeError("These limits would miss threads that already run")
    disable_dumping()
    _no_new_privileges()
    for limit, value in (
        (resource.RLIMIT_CORE, 0),
        (resource.RLIMIT_AS, memory),
        (resource.RLIMIT_FSIZE, output),
        (resource.RLIMIT_CPU, cpu),
    ):
        if value or limit == resource.RLIMIT_CORE:
            resource.setrlimit(limit, (value, value))
    # libffi finds its own code in this process's memory map. Without that it
    # would write some to memory, which the SELinux policy never lets run.
    _landlock(["/usr", "/etc", "/dev/null", "/dev/urandom", "/proc/self", *read])
    _seccomp(network, execute)
