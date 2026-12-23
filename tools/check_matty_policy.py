#!/usr/bin/python3 -IB
"""Verify Matty in a linked Fedora SELinux binary policy with python3-setools.

Run python3 tools/check_matty_policy.py /path/to/linked/policy.NN
The checks use the binary's Boolean defaults and include attribute rules.
They do not load the policy, inspect live labels or exercise a running app.
"""

import argparse
from collections import defaultdict

try:
    import setools
except ImportError:
    raise SystemExit("Missing python3-setools. Use Fedora's /usr/bin/python3.") from None

APP = "matty_plasma_t"
ENTRY = "matty_plasma_exec_t"
SSO = "matty_plasma_sso_t"
SSO_ENTRY = "matty_plasma_sso_exec_t"
DATA = "matty_plasma_data_t"
SHM = "matty_plasma_shm_t"
LOGIN = "unconfined_t"
MEDIA, LIVE, BUS, WALLET = (f"matty_plasma_{name}_t" for name in ("media", "live", "bus", "wallet"))
HELPERS = {domain: domain.removesuffix("_t") + "_exec_t" for domain in (MEDIA, LIVE, BUS, WALLET)}
DECODERS = {MEDIA, LIVE}
PIXELS = "matty_plasma_pixels_t"
BUS_TMP = "matty_plasma_bus_tmp_t"


def effective_rules(policy):
    """Scan once. Include allows inherited through both source and target attributes."""
    sources = defaultdict(set)
    for domain in (APP, SSO, *HELPERS, LOGIN):
        symbol = policy.lookup_type(domain)
        for term in (symbol, *symbol.attributes()):
            sources[term].add(domain)
    app, entry = policy.lookup_type(APP), policy.lookup_type(ENTRY)
    launch_targets = {app, entry, *app.attributes(), *entry.attributes()}
    allows = defaultdict(set)
    transitions = set()
    for rule in policy.terules():
        if rule.source not in sources:
            continue
        kind, cls = str(rule.ruletype), str(rule.tclass)
        if kind != "allow" and (kind, cls) != ("type_transition", "process"):
            continue
        if not rule.enabled():
            continue
        for source in sources[rule.source]:
            # Only inspect login-domain rules relevant to starting Matty.
            if source == LOGIN and rule.target not in launch_targets:
                continue
            for target in rule.target.expand():
                if source == LOGIN and target not in (app, entry):
                    continue
                if kind == "allow":
                    allows[source, str(target), cls].update(rule.perms)
                else:
                    transitions.add((source, str(target), str(rule.default)))
    return allows, transitions


def verify(policy):
    allows, transitions = effective_rules(policy)
    failures = []

    def members(*attributes):
        return {str(t) for name in attributes for t in policy.lookup_typeattr(name).expand()}

    def require(source, target, cls, permissions):
        policy.lookup_type(target)
        missing = set(permissions.split()) - allows.get((source, target, cls), set())
        if missing:
            failures.append(f"{source} -> {target} {cls} missing {' '.join(sorted(missing))}")

    role = policy.lookup_role("unconfined_r")
    children = [(LOGIN, ENTRY, APP), (APP, SSO_ENTRY, SSO)]
    for parent, entry, child in children + [(APP, entry, child) for child, entry in HELPERS.items()]:
        domain = policy.lookup_type(child)
        if domain.ispermissive or any("unconfined" in str(a) for a in domain.attributes()):
            failures.append(f"{child} is permissive or has an unconfined attribute")
        if domain not in role.types():
            failures.append(f"unconfined_r cannot enter {child}")
        if (parent, entry, child) not in transitions:
            failures.append(f"missing automatic transition from {parent} via {entry} to {child}")
        require(parent, entry, "file", "execute")
        require(parent, child, "process", "transition")
        require(child, entry, "file", "entrypoint")
        require(child, "matty_plasma_ro_t", "file", "open read map")
        if parent == APP:
            # The launcher starts these two, then gives up new privileges, then starts the others.
            if child not in (BUS, WALLET):
                require(parent, child, "process2", "nnp_transition")
            elif "nnp_transition" in allows.get((parent, child, "process2"), set()):
                failures.append(f"{child} must not start once {parent} has given up new privileges")
        if child in HELPERS:
            continue
        require(child, child, "tcp_socket", "create connect read write")
        require(child, "http_port_t", "tcp_socket", "name_connect")
        require(child, "unreserved_port_t", "tcp_socket", "name_connect")
    require(BUS, "unconfined_dbusd_t", "dbus", "acquire_svc send_msg")
    require(BUS, "session_dbusd_tmp_t", "sock_file", "write")
    require(WALLET, "unconfined_dbusd_t", "dbus", "send_msg")
    require(WALLET, LOGIN, "dbus", "send_msg")
    require(WALLET, "session_dbusd_tmp_t", "sock_file", "write")
    require(WALLET, "user_tmp_t", "dir", "search")  # /run/user, on the way to that socket.
    require(BUS, BUS_TMP, "sock_file", "create write unlink")
    require(APP, BUS_TMP, "sock_file", "write")
    require(APP, BUS, "unix_stream_socket", "connectto")
    require(LIVE, LIVE, "udp_socket", "create bind read write")
    for domain in DECODERS:
        require(domain, PIXELS, "file", "create read write map")
        require(APP, PIXELS, "file", "read map")
    require(APP, DATA, "file", "create open read write rename unlink")
    require(APP, DATA, "dir", "create search add_name remove_name")
    require(APP, APP, "udp_socket", "create bind read write")
    require(APP, "user_fonts_cache_t", "file", "open read map")
    require(APP, "udev_var_run_t", "file", "open read")
    require(APP, "cgroup_t", "dir", "search")
    require(SSO, "cgroup_t", "dir", "search")
    require(APP, "sysctl_net_t", "file", "open read")
    require(APP, "syslogd_var_run_t", "sock_file", "write")
    require(APP, "unreserved_port_t", "udp_socket", "name_bind")
    require(SSO, "matty_plasma_sso_tmp_t", "file", "create open read write unlink")
    require(SSO, SSO, "user_namespace", "create")
    require(SSO, SSO, "cap_userns", "sys_admin")
    require(SSO, SSO, "process", "setcap")

    unconfined = members("unconfined_domain_type") | {LOGIN}
    for source, entry, dest in transitions:
        if source != LOGIN and (dest in unconfined or (source != APP and dest in (APP, SSO, *HELPERS))):
            failures.append(f"unexpected automatic transition from {source} to {dest} through {entry}")

    home_and_tmp = members("user_home_type", "tmpfile", "tmpfsfile", "user_tmp_type") | {"admin_home_t"}
    # Fedora also assigns exec_type to some temporary build files. Check those
    # for execution separately from writes to installed system executables.
    installed = members("exec_type") - home_and_tmp
    system = (
        installed
        | members("base_ro_file_type", "security_file_type")
        | {
            ENTRY,
            SSO_ENTRY,
            *HELPERS.values(),
            "matty_plasma_ro_t",
            "rpm_var_lib_t",
            "semanage_store_t",
            "selinux_var_lib_t",
            "security_t",
        }
    )
    secrets = {"ssh_home_t", "gpg_secret_t", "gkeyringd_gnome_home_t", "mozilla_home_t", "shadow_t"}
    shared = {"user_home_t", "config_home_t", "cache_home_t", "data_home_t"}
    private = {DATA, "matty_plasma_export_t"} | shared
    cross_tmp = {
        APP: {"matty_plasma_sso_tmp_t", PIXELS, BUS_TMP},
        SSO: {"matty_plasma_tmp_t", SHM, PIXELS, BUS_TMP},
        **{domain: {"matty_plasma_sso_tmp_t", "matty_plasma_tmp_t", SHM} for domain in HELPERS},
    }
    for name in secrets | shared:
        policy.lookup_type(name)
    mutate = set("append create link relabelfrom relabelto rename setattr unlink write".split())
    admin = {
        "security": set("load_policy setbool setcheckreqprot setenforce setsecparam".split()),
        "capability": set(
            "sys_admin sys_module sys_ptrace sys_chroot sys_rawio sys_boot net_admin net_raw "
            "dac_override dac_read_search setuid setgid setpcap".split()
        ),
        "capability2": {"mac_admin", "mac_override", "bpf", "perfmon", "syslog"},
    }
    for (source, target, cls), permissions in allows.items():
        if source == LOGIN:
            continue
        forbidden = set(admin.get(cls, ()))
        # Chromium may configure its own noninitial user namespace. These
        # permissions never substitute for the host capability checks above.
        if cls == "cap_userns":
            forbidden.update({"dac_override", "dac_read_search", "net_raw", "net_admin"})
            if (source, target) != (SSO, SSO):
                forbidden.update({"sys_admin", "sys_chroot", "sys_ptrace"})
        if cls == "user_namespace" and source != SSO:
            forbidden.add("create")
        if cls == "dbus" and (source != BUS or target == "system_dbusd_t"):
            forbidden.add("acquire_svc")
        if source not in (BUS, WALLET):
            # The session bus can start programs outside any sandbox, and has the wallet on it.
            if cls == "sock_file" and target == "session_dbusd_tmp_t":
                forbidden.update({"open", "read", "write"})
        if source in DECODERS | {WALLET}:
            # The decoders get descriptors and the wallet helper gets text, from Matty only.
            if cls in {"file", "dir", "lnk_file"} and target in private | {"matty_plasma_tmp_t"}:
                forbidden.update(mutate - {"append"} | {"open", "search", "add_name", "remove_name"})
        if source in DECODERS:
            # No session socket or desktop service either.
            # Fedora lets every domain ask the resolver. The system call filter does not.
            if cls == "sock_file" and target in home_and_tmp:
                forbidden.update({"open", "write"})
            if cls == "unix_stream_socket" and target in unconfined | {APP, SSO, BUS, "xserver_t"}:
                forbidden.add("connectto")
        if source in HELPERS and (cls == "tcp_socket" or (cls == "udp_socket" and source != LIVE)):
            forbidden.update({"create", "bind", "connect", "name_connect", "name_bind", "node_bind"})
        if source == SSO and cls == "sock_file" and target in {"syslogd_var_run_t", "pcscd_var_run_t"}:
            forbidden.update({"open", "read", "write"})
            if target == "pcscd_var_run_t":
                forbidden.add("getattr")
        if source == APP and target == SSO and cls == "process":
            forbidden.add("noatsecure")
        if cls == "tcp_socket":
            forbidden.update({"listen", "accept", "name_bind"})
        if cls in {"key", "key_socket"} and target in unconfined:
            forbidden.update({"read", "write", "setattr", "create"})
        if target in {"cgroup_t", "sysctl_net_t"} and cls in {"file", "dir"}:
            forbidden.update(mutate | {"add_name", "remove_name"})
            if target == "cgroup_t":
                forbidden.update({"open", "read", "map"})
        if cls == "filesystem":
            forbidden.update({"mount", "remount", "unmount", "relabelfrom", "relabelto"})
        if cls in {"rawip_socket", "packet_socket", "tun_socket"}:
            forbidden.update({"create", "bind", "connect", "listen", "accept", "write", "sendto"})
        if cls in {"bpf", "perf_event", "kernel_service"}:
            forbidden.update(permissions)
        if cls in {"shm", "sem"} and target in unconfined:
            forbidden.update(permissions)
        if cls == "chr_file" and target in {
            "dma_device_t",
            "input_device_t",
            "mouse_device_t",
            "video_device_t",
            "memory_device_t",
        }:
            forbidden.update({"open", "read", "write", "map"})
        if cls == "file" and target == "udev_var_run_t":
            forbidden.update({"create", "write", "append", "unlink"})
        if cls == "process":
            if target in unconfined or (source, target) == (SSO, APP):
                forbidden.update({"transition", "dyntransition"})
            if (source, target) != (SSO, SSO):
                forbidden.add("setcap")
            if target != source:
                forbidden.update({"ptrace", "setcurrent", "setexec"})
            else:
                forbidden.update({"execmem", "execheap", "execstack"})
        if target in system and cls in {"file", "dir", "lnk_file"}:
            forbidden.update(mutate, {"add_name", "remove_name", "rmdir", "reparent"})
        if source == SSO and target in private and cls in {"file", "lnk_file", "dir"}:
            forbidden.update(mutate, {"open", "read", "map", "add_name", "remove_name"})
        if cls == "file":
            if target == LOGIN or (source, target) == (SSO, APP):
                forbidden.update({"open", "write", "append"})
            if target == "user_tmp_t" or target in cross_tmp[source]:
                forbidden.add("open")
            if target in home_and_tmp or target == SHM:
                forbidden.update({"execute_no_trans", "entrypoint"})
                if (source, target) != (APP, SHM):
                    forbidden.update({"execmod", "execute"})
            if target in secrets | shared | {"etc_t"}:
                forbidden.update(mutate)
            # KWallet keeps its files under ~/.local/share, sometimes with an empty password.
            if target in secrets | {"data_home_t"}:
                forbidden.update({"open", "read", "map"})
        if extra := permissions & forbidden:
            failures.append(f"unexpected {source} -> {target} {cls} {' '.join(sorted(extra))}")
    return sorted(failures)


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("policy", help="Linked binary SELinux policy")
    args = parser.parse_args()
    try:
        failures = verify(setools.SELinuxPolicy(args.policy))
    except (OSError, setools.exception.SEToolsException) as exc:
        parser.error(str(exc))
    for failure in failures:
        print("FAIL", failure)
    if not failures:
        print(
            "PASS  Matty, SSO, decoder, wallet and bus filter transitions, confinement, data isolation and network rules in the linked policy."
        )
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
