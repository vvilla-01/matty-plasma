# Checking Matty on Fedora 45 with SELinux

Use the desktop account that runs Matty. From the matching source tree, run one of these commands with Fedora’s Python and the `python3-libselinux` bindings. Neither command needs elevated privileges.

| Installation | Command |
| --- | --- |
| Per-user installation in `~/.local` | `/usr/bin/python3 -IB tools/check_selinux.py` |
| System RPM under `/usr` | `/usr/bin/python3 -IB tools/check_selinux.py --system` |

The verifier checks kernel enforcement and the configured `targeted` policy. It compares each installed object’s SELinux **type** with the host policy’s file-context lookup for the same path and file class. Local policy overrides therefore count. It reads directory entries and metadata without opening file contents, launching Matty, querying the wallet, reading audit records, changing permissions or relabeling anything.

A zero exit status means the checks passed. A nonzero status indicates a finding, an unavailable prerequisite or an invalid invocation. An absent optional configuration or cache is normal before first use. Check that the selected installation exists and that the XDG environment matches the desktop session before investigating a mismatch.

## Coverage

- Checks the launcher, application tree, desktop entry, icons, AppStream metadata and notification definition. The launcher must be executable by its owner. Installed objects must belong to the desktop user or, for the RPM, root. Group or other write access and set-user-ID or set-group-ID bits are flagged.
- Checks `/etc/xdg/matty-plasma/defaults.json` if present and the caller’s `matty-plasma` folders under `XDG_CONFIG_HOME` and `XDG_CACHE_HOME`. These default to `~/.config` and `~/.cache`. The Qt cache under `ceo.villa.MattyPlasma` is checked too. Private settings and history trees require owner-only access. Private files must be non-executable and have a single hard link. The shared cache root and Qt’s generated QML, shader and pipeline caches may be readable by others.
- Opens each pathname component without following symbolic links. Only links inside the optional per-user runtime are permitted. Their own ownership and type are checked. Link destinations are outside the check.

A passing result does not verify package integrity, prove a separate Matty process domain, or establish that every feature is allowed. A desktop session can run in an unconfined domain while the host enforces targeted policy. See [Red Hat’s guide to confined and unconfined users](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html/using_selinux/managing-confined-and-unconfined-users).

## Check RPM paths before installing

For a trusted local build, set `package` to the RPM path and run the following in Bash.

```bash
set -o pipefail
rpm -qp --queryformat '[%{FILEMODES}\t%{FILENAMES}\n]' "$package" |
    /usr/bin/python3 -IB tools/check_selinux.py --rpm-manifest
```

This checks mapped destination types and basic modes from the manifest without installing the RPM. It uses the intended `/usr` paths because a temporary build directory has its own policy mapping. Run the system check after installation to verify actual labels and ownership.

## Administrator review of a blocked operation

Record the operation, time, installation method and Matty version. Keep SELinux enforcing. An administrator with existing audit access can reproduce the issue and review recent records in an authorized shell.

```sh
ausearch -m AVC,USER_AVC,SELINUX_ERR,USER_SELINUX_ERR -ts recent
```

Correlate the timestamp, executable, source and target contexts, object class and denied permission. The executable may be Python. Review only the relevant events and redact personal paths, arguments and identifiers before sharing findings. A missing event alone cannot establish that SELinux allowed the operation. Investigate file ownership, expected labels and application errors before considering policy changes. See [Red Hat’s SELinux troubleshooting procedure, section 5.1](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/html-single/using_selinux/index).
