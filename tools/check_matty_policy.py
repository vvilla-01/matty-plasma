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
MEDIA, LIVE, VOICE, ENCODE, BUS, WALLET, FILES, SOUND = (
    f"matty_plasma_{name}_t"
    for name in ("media", "live", "voice", "encode", "bus", "wallet", "files", "sound")
)
DECODERS = {MEDIA, LIVE, VOICE, ENCODE}
# These reach more of the login session than the application does.
SESSION = {BUS, WALLET, FILES, SOUND}
HELPERS = {domain: domain.removesuffix("_t") + "_exec_t" for domain in sorted(DECODERS | SESSION)}
PIXELS = "matty_plasma_pixels_t"
BUS_TMP, SOUND_TMP = "matty_plasma_bus_tmp_t", "matty_plasma_sound_tmp_t"
FILES_SHM = "matty_plasma_files_shm_t"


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
            # The launcher starts these four, then gives up new privileges, then starts the others.
            if child not in SESSION:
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
    require(FILES, "unconfined_dbusd_t", "dbus", "send_msg")
    require(FILES, LOGIN, "dbus", "send_msg")
    require(FILES, "session_dbusd_tmp_t", "sock_file", "write")
    require(FILES, "user_tmp_t", "dir", "search")
    for target in ("user_home_t", "user_tmp_t", "audio_home_t", "dosfs_t", "nfs_t", "cifs_t", "fusefs_t"):
        require(FILES, target, "file", "create open read write rename unlink")
        for domain in (APP, MEDIA, ENCODE):
            require(domain, target, "file", "getattr read")
    require(APP, FILES, "fd", "use")
    require(APP, FILES, "fifo_file", "getattr write")
    require(FILES, DATA, "dir", "create search")
    require(FILES, "config_home_t", "file", "open read watch")
    require(FILES, MEDIA, "process", "transition")
    require(MEDIA, FILES_SHM, "file", "read write")
    require(BUS, "system_dbusd_t", "dbus", "send_msg")
    require(BUS, "NetworkManager_t", "dbus", "send_msg")
    for server, folder, clients in ((BUS, BUS_TMP, (APP,)), (SOUND, SOUND_TMP, (APP, SSO, VOICE))):
        require(server, "user_tmp_t", "dir", "search add_name write")
        require(server, folder, "sock_file", "create write unlink")
        for client in clients:
            require(client, "user_tmp_t", "dir", "search")
            require(client, folder, "dir", "search")
            require(client, folder, "sock_file", "write")
            require(client, server, "unix_stream_socket", "connectto")
    require(SOUND, "user_tmp_t", "sock_file", "write")
    require(SOUND, LOGIN, "unix_stream_socket", "connectto")
    for domain in (LIVE, VOICE):
        require(domain, domain, "udp_socket", "create bind read write")
    require(VOICE, VOICE, "tcp_socket", "create connect read write")
    require(VOICE, "unreserved_port_t", "tcp_socket", "name_connect")
    require(ENCODE, "dri_device_t", "chr_file", "open read write ioctl map")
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
        if (source, dest) == (FILES, MEDIA):
            continue  # Previews in the picker for remote controls.
        if source != LOGIN and (dest in unconfined or (source != APP and dest in (APP, SSO, *HELPERS))):
            failures.append(f"unexpected automatic transition from {source} to {dest} through {entry}")

    home_and_tmp = members("user_home_type", "tmpfile", "tmpfsfile", "user_tmp_type") | {"admin_home_t"}
    # Fedora also assigns exec_type to some temporary build files. Check those
    # for execution separately from writes to installed system executables.
    # The files on a network file system are the person's, not installed.
    network = {"nfs_t", "cifs_t"}
    installed = members("exec_type") - home_and_tmp - network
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
    chosen = {"user_home_t", "audio_home_t", "matty_plasma_export_t", "dosfs_t", "fusefs_t"} | network
    cross_tmp = {
        APP: {"matty_plasma_sso_tmp_t", PIXELS, BUS_TMP, SOUND_TMP, FILES_SHM},
        SSO: {SHM, PIXELS, BUS_TMP, SOUND_TMP, FILES_SHM},
        **{domain: {"matty_plasma_sso_tmp_t", SHM} for domain in HELPERS},
    }
    for domain in DECODERS:
        cross_tmp[domain].add(FILES_SHM)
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
        if source not in (BUS, WALLET, FILES):
            # The session bus can start programs outside any sandbox, and has the wallet on it.
            if cls == "sock_file" and target == "session_dbusd_tmp_t":
                forbidden.update({"open", "read", "write"})
        if source != BUS:
            if cls == "sock_file" and target == "system_dbusd_var_run_t":
                forbidden.update({"open", "read", "write"})
            if cls == "dbus" and target in {"system_dbusd_t", "NetworkManager_t"}:
                forbidden.add("send_msg")
            # Not the services that Fedora lets every domain talk to, once it has a bus.
            if source not in (WALLET, FILES) and cls == "dbus" and target in {LOGIN, "unconfined_dbusd_t"}:
                forbidden.add("send_msg")
        if source in DECODERS | {WALLET, BUS, SOUND}:
            # The decoders get descriptors and these helpers get text, from Matty only.
            if cls in {"file", "dir", "lnk_file"} and target in private:
                forbidden.update(mutate - {"append"} | {"open", "search", "add_name", "remove_name"})
        if source in {APP, SSO, *DECODERS}:
            # A new file in the home folder or the login session's own could run at the next login.
            # What the person chose arrives open and for reading only.
            if cls in {"file", "dir", "lnk_file", "sock_file", "fifo_file"} and (
                target in shared | chosen | {"user_home_dir_t", "user_fonts_cache_t", "systemd_unit_file_t"}
                or (target == "user_tmp_t" and cls != "sock_file")
            ):
                # Keyboard layouts and the like arrive open for both.
                forbidden.update(
                    mutate - ({"write", "append"} if (target, cls) == ("user_tmp_t", "file") else set())
                )
                forbidden.update({"create", "add_name", "remove_name", "rmdir", "reparent"})
            if cls == "dir" and target in chosen:
                forbidden.update({"open", "read", "search"})
            if cls == "file" and target in shared | chosen:
                forbidden.update({"open", "map"})
            if cls == "sock_file":
                forbidden.update({"create", "unlink", "rename"} if target == "user_tmp_t" else ())
        if source == APP and cls == "dir" and target == "tmp_t":
            forbidden.update({"add_name", "write"})
        if source in DECODERS:
            # No session socket or desktop service either, but for the sound filter.
            # Fedora lets every domain ask the resolver. The system call filter does not.
            if cls == "sock_file" and target in home_and_tmp and (source, target) != (VOICE, SOUND_TMP):
                forbidden.update({"open", "write"})
            if cls == "unix_stream_socket" and target in unconfined | {
                *(APP, SSO, BUS, WALLET, FILES, "xserver_t", "system_dbusd_t"),
                *([] if source == VOICE else [SOUND]),
            }:
                forbidden.add("connectto")
            if cls == "chr_file" and target == "dri_device_t" and source != ENCODE:
                forbidden.update({"open", "read", "write", "map"})
        if source in HELPERS and (
            (cls == "tcp_socket" and source != VOICE)
            or (cls == "udp_socket" and source not in (LIVE, VOICE))
        ):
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
            if (target == "user_tmp_t" and source != FILES) or target in cross_tmp[source]:
                forbidden.add("open")
            if target in home_and_tmp or target == SHM:
                forbidden.update({"execute_no_trans", "entrypoint"})
                if (source, target) not in ((APP, SHM), (FILES, FILES_SHM)):
                    forbidden.update({"execmod", "execute"})
            if target in secrets | shared | {"etc_t"} and (source, target) != (FILES, "user_home_t"):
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
            "PASS  Matty, SSO, decoder, wallet, files, sound and bus filter transitions, confinement, data isolation and network rules in the linked policy."
        )
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
