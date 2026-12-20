"""Synthetic audit records only. No live logs or elevated privileges needed."""

import io
import json
import time
import unittest
from contextlib import redirect_stdout
from subprocess import CompletedProcess
from unittest.mock import patch

from tools import audit_matty

AVC = (
    'avc:  denied  { read write } for pid=4511 comm="python3" path="/home/private/secret" '
    "scontext=private_u:staff_r:matty_plasma_t:s0:c11,c99 "
    "tcontext=system_u:object_r:user_tmp_t:s0 tclass=file permissive=0"
)
OTHER = AVC.replace("matty_plasma_t", "unconfined_t")


def record(message, kind="AVC", serial=17):
    return f"type={kind} msg=audit(1800000000.123:{serial}): {message}\n"


def invoke(*args, stdin=""):
    output = io.StringIO()
    with patch("sys.stdin", io.StringIO(stdin)), redirect_stdout(output):
        status = audit_matty.main(list(args))
    return status, output.getvalue()


def reply(code, out="", err=""):
    return CompletedProcess([], code, out, err)


class AuditTests(unittest.TestCase):
    def test_domain_redaction_and_permissive(self):
        log = "node=private " + record(AVC.replace("permissive=0", "permissive=1"))
        status, text = invoke("--input", "-", stdin=log)
        self.assertEqual(status, 1)
        self.assertIn(
            "would deny (permissive) { read write }  matty_plasma_t -> user_tmp_t  class file", text
        )
        for sensitive in ("4511", "private", "secret", "python3", "c99", "1800000000"):
            self.assertNotIn(sensitive, text)

    def test_user_avc_target_and_granted(self):
        denial = OTHER.replace("user_tmp_t", "matty_plasma_cache_t")
        log = record(f"pid=2 msg='{denial}'", "USER_AVC")
        log += record(AVC.replace("denied", "granted"), serial=18)
        status, text = invoke("--input", "-", stdin=log)
        self.assertEqual(status, 1)
        self.assertIn("unconfined_t -> matty_plasma_cache_t", text)
        self.assertEqual(text.count("Matty event "), 1)

    def test_user_avc_preserves_mixed_case_service_type_and_redacts_broker_details(self):
        body = (
            "pid=775 subj=system_u:system_r:system_dbusd_t:s0 "
            "msg='avc: denied { send_msg } for scontext=private_u:staff_r:matty_plasma_t:s0:c11,c99 "
            "tcontext=system_u:system_r:NetworkManager_t:s0 tclass=dbus permissive=0 "
            'exe="/usr/bin/dbus-broker" hostname=private.example terminal=?\''
        )
        status, text = invoke("--input", "-", stdin=record(body, "USER_AVC"))
        self.assertEqual(status, 1)
        self.assertIn("denied { send_msg }  matty_plasma_t -> NetworkManager_t  class dbus", text)
        for sensitive in ("775", "private", "system_u", "staff_r", "c99", "dbus-broker", "system_dbusd"):
            self.assertNotIn(sensitive, text)
        invalid = body.replace("NetworkManager_t", "NetworkManager/private_t")
        status, text = invoke("--input", "-", stdin=record(invalid, "USER_AVC"))
        self.assertEqual(status, 3)
        self.assertIn("matty_plasma_t -> ?  class dbus", text)
        self.assertNotIn("private", text)

    def test_group_by_node_timestamp_and_serial_in_either_order(self):
        for kind, field in (("SYSCALL", "exe"), ("PATH", "name")):
            companion = record(f'{field}="/usr/bin/matty-plasma"', kind)
            for first in (True, False):
                with self.subTest(kind=kind, first=first):
                    log = record(OTHER) + record(OTHER.replace("read write", "ioctl"))
                    log += "node=other " + record(OTHER)
                    log += record(OTHER, serial=18)
                    log += record(OTHER).replace("1800000000", "1800000001")
                    log = companion + log if first else log + companion
                    status, text = invoke("--input", "-", stdin=log)
                    self.assertEqual(status, 1)
                    self.assertEqual(text.count("Matty event "), 1)
                    self.assertEqual(text.count("denied {"), 2)

    def test_exclude_unrelated_and_incidental_matches(self):
        log = record(OTHER.replace("user_tmp_t", "not_matty_plasma_t"))
        log += record('exe="/usr/bin/matty-plasma-other"', "SYSCALL")
        log += record('name="/tmp/matty-plasma"', "PATH")
        log += record('a0="/usr/bin/matty-plasma"', "EXECVE")
        log += record('name="private exe=/usr/bin/matty-plasma private"', "PATH")
        self.assertEqual(invoke("--input", "-", stdin=log)[0], 0)

    def test_pid_matches_only_exact_unconfined_process(self):
        log = record(OTHER) + record(OTHER.replace("pid=", "ppid="), serial=18)
        log += record(OTHER.replace("unconfined_t", "another_t"), serial=19)
        self.assertEqual(invoke("--input", "-", stdin=log)[0], 0)
        self.assertEqual(invoke("--input", "-", "--pid", "451", stdin=log)[0], 0)
        status, text = invoke("--input", "-", "--pid", "4511", stdin=log)
        self.assertEqual(status, 1)
        self.assertEqual(text.count("denied {"), 1)

    def test_kernel_records_are_partial(self):
        for prefix in ("[ 24.00] audit: type=1400 audit(1800000000.123:17): ", "kernel: "):
            status, text = invoke("--input", "-", stdin=prefix + AVC)
            self.assertEqual(status, 3)
            self.assertIn("PARTIAL", text)
            self.assertIn("matty_plasma_t", text)

    def test_unavailable_empty_or_truncated_input(self):
        for log in ("", "noise", record("avc: denied {"), record(OTHER) + "type=AVC"):
            self.assertEqual(invoke("--input", "-", stdin=log)[0], 2)
        status, text = invoke("--input", "/no/such/private/file")
        self.assertEqual(status, 2)
        self.assertNotIn("private", text)

    @patch("tools.audit_matty.subprocess.run")
    def test_no_matches_needs_an_explicit_diagnostic(self, run):
        run.side_effect = [reply(1, err="<no matches>\n"), reply(0)]
        self.assertEqual(invoke()[0], 0)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(
            run.call_args_list[0].args[0],
            ["/usr/bin/ausearch", "--input-logs", "-m", "AVC,USER_AVC", "-ts", "recent"],
        )

    @patch("tools.audit_matty.subprocess.run")
    def test_broker_only_denial_counts_and_is_redacted(self, run):
        line = "selinux/avc: avc:  denied  { acquire_svc } for scontext=x:y:matty_plasma_t:s0 tcontext=x:y:unconfined_dbusd_t:s0 tclass=dbus permissive=0 private"
        run.side_effect = [reply(1, err="<no matches>\n"), reply(0, json.dumps({"MESSAGE": line}))]
        code, text = invoke("--since", "1700000000")
        self.assertEqual(code, 1)
        self.assertIn("acquire_svc", text)
        self.assertNotIn("private", text)
        self.assertIn("_COMM=dbus-broker", run.call_args.args[0])
        self.assertIn("@1700000000", run.call_args.args[0])

    @patch("tools.audit_matty.subprocess.run")
    def test_exact_installer_window_uses_local_audit_date_and_journal_epoch(self, run):
        run.side_effect = [reply(1, err="Permission denied"), reply(0)]
        when = 1700000000
        self.assertEqual(invoke("--since", str(when))[0], 2)
        stamp = time.strftime("%m/%d/%y %H:%M:%S", time.localtime(when))
        self.assertEqual(run.call_args_list[0].args[0][-2:], stamp.split())
        self.assertEqual(run.call_args_list[1].args[0][5:7], ["--since", f"@{when}"])

    @patch("tools.audit_matty.subprocess.run")
    def test_ausearch_denials_and_partial_results(self, run):
        run.side_effect = [reply(0, record(AVC)), reply(0)]
        self.assertEqual(invoke()[0], 1)
        run.side_effect = [reply(0, record(AVC), err="Error reading private file"), reply(0)]
        status, text = invoke()
        self.assertEqual(status, 3)
        self.assertNotIn("private", text)

    @patch("tools.audit_matty.subprocess.run")
    def test_partial_journal_joins_audit_id_in_same_boot(self, run):
        rows = [
            ("boot1", "AVC", OTHER),
            ("boot2", "AVC", OTHER),
            ("boot1", "SYSCALL", 'exe="/usr/bin/matty-plasma"'),
        ]
        journal = "\n".join(
            json.dumps({"_BOOT_ID": boot, "_AUDIT_ID": "31", "_AUDIT_TYPE_NAME": kind, "MESSAGE": message})
            for boot, kind, message in rows
        )
        run.side_effect = [reply(1, err="Permission denied private\n<no matches>"), reply(0, journal)]
        status, text = invoke("--start", "boot")
        self.assertEqual(status, 3)
        self.assertIn("-b", run.call_args.args[0])
        self.assertIn("PARTIAL", text)
        self.assertEqual(text.count("denied {"), 1)
        self.assertNotIn("private", text)

    @patch("tools.audit_matty.subprocess.run")
    def test_never_pass_on_inaccessible_sources(self, run):
        for result in (reply(1), reply(1, err="Permission denied"), FileNotFoundError()):
            run.side_effect = [result, reply(0)]
            self.assertEqual(invoke()[0], 2)
            self.assertIn("10 minutes ago", run.call_args.args[0])
