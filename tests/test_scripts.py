"""Tests for the lab scripts. All data here is made up.

Usage: uv run python -m unittest discover tests
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import collect_diagnostics as diagnostics
import export_tickets
import finish_windows
import inject_fault
import install_windows
import new_lab_env
import pc_monitor
import set_up_support
import ticket_metrics as metrics

HEADER = "ID;Title;Opening date;Resolution date\n"


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class TicketMetricsTests(TempFolderTest):
    def calculate(self, *lines: str, header: str = HEADER, encoding: str = "utf-8") -> dict:
        path = self.folder / "tickets.csv"
        path.write_text(header + "\n".join(lines), encoding=encoding)
        return metrics.calculate(metrics.read_rows(path))

    def test_even_number_of_tickets(self):
        result = self.calculate("1;A;2026-01-05 09:00;2026-01-05 09:10",
                                "2;B;2026-01-05 09:00;2026-01-05 09:20",
                                "3;C;2026-01-05 09:00;2026-01-05 09:40",
                                "4;D;2026-01-05 09:00;2026-01-05 14:00")
        self.assertEqual((result["counted"], result["average"], result["median"], result["max"], result["sla_percent"]),
                         (4, 92.5, 30, 300, 75))

    def test_odd_number_of_tickets_uses_middle_value(self):
        result = self.calculate("1;A;2026-01-05 09:00;2026-01-05 10:00",
                                "2;B;2026-01-05 09:00;2026-01-05 09:05",
                                "3;C;2026-01-05 09:00;2026-01-05 09:15")
        self.assertEqual(result["median"], 15)

    def test_exactly_240_minutes_is_met_and_241_is_missed(self):
        result = self.calculate("1;A;2026-01-05 09:00;2026-01-05 13:00",
                                "2;B;2026-01-05 09:00;2026-01-05 13:01")
        self.assertEqual(result["sla_percent"], 50)

    def test_ticket_that_runs_past_midnight(self):
        self.assertEqual(self.calculate("1;A;2026-01-05 23:50;2026-01-06 00:20")["average"], 30)

    def test_unsolved_tickets_are_skipped_and_counted(self):
        result = self.calculate("1;A;2026-01-05 09:00;2026-01-05 09:30", "2;B;2026-01-05 09:00;")
        self.assertEqual((result["counted"], result["skipped"]), (1, 1))

    def test_comma_separated_file_with_byte_order_mark(self):
        result = self.calculate('1,"A, B",2026-01-05 09:00:00,2026-01-05 09:30:30',
                                header=HEADER.replace(";", ","), encoding="utf-8-sig")
        self.assertEqual(result["tickets"], [("A, B", 30.5)])

    def test_missing_column_lists_the_real_names(self):
        with self.assertRaisesRegex(ValueError, r"Available: ID \| Title \| Opening date"):
            self.calculate("1;A;2026-01-05 09:00", header="ID;Title;Opening date\n")

    def test_no_solved_tickets_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "No tickets have both dates"):
            self.calculate("1;A;2026-01-05 09:00;")

    def test_empty_file_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "no tickets"):
            self.calculate()

    def test_markdown_summary(self):
        result = self.calculate("1;A;2026-01-05 09:00;2026-01-05 09:30")
        self.assertIn("| 1 | 30 | 30 | 30 | 100% |", metrics.to_markdown(result, 240))


class LabEnvTests(TempFolderTest):
    def test_creates_two_different_long_passwords(self):
        path = self.folder / ".env"
        self.assertTrue(new_lab_env.create_env(path))
        values = dict(line.split("=", 1) for line in path.read_text().splitlines())
        self.assertEqual(set(values), {"DB_ROOT_PASSWORD", "DB_PASSWORD"})
        self.assertNotEqual(values["DB_ROOT_PASSWORD"], values["DB_PASSWORD"])
        self.assertTrue(all(len(value) == 48 for value in values.values()))

    def test_never_overwrites_an_existing_file(self):
        path = self.folder / ".env"
        path.write_text("DB_PASSWORD=keep-me\n")
        self.assertFalse(new_lab_env.create_env(path))
        self.assertEqual(path.read_text(), "DB_PASSWORD=keep-me\n")


class DiagnosticsTests(unittest.TestCase):
    def test_finds_the_gateway(self):
        output = ("Active Routes:\n"
                  "Network Destination        Netmask          Gateway       Interface  Metric\n"
                  "          0.0.0.0          0.0.0.0         10.0.2.2        10.0.2.15     25\n")
        self.assertEqual(diagnostics.parse_gateway(output), "10.0.2.2")

    def test_no_gateway_when_disconnected(self):
        self.assertIsNone(diagnostics.parse_gateway("Active Routes:\n  None\n"))

    def test_reads_a_firewall_rule(self):
        rule = diagnostics.parse_firewall_rule("v2.31|Action=Allow|Active=FALSE|Dir=In|Protocol=6|LPort=3389|")
        self.assertEqual((rule["Active"], rule["LPort"]), ("FALSE", "3389"))

    def test_reads_user_names_with_spaces(self):
        output = ("\nUser accounts for \\\\USER-PC01\n\n" + "-" * 79 + "\n"
                  + "Administrator".ljust(25) + "Front Desk".ljust(25) + "labadmin".ljust(25) + "\n"
                  + "labuser".ljust(25) + "\nThe command completed successfully.\n")
        self.assertEqual(diagnostics.parse_user_names(output),
                         ["Administrator", "Front Desk", "labadmin", "labuser"])


class InstallWindowsTests(TempFolderTest):
    """Setup wipes the VM's disk, so these checks matter."""

    def test_allows_a_powered_off_empty_vm(self):
        self.assertIsNone(install_windows.reason_not_to_install({"VMState": "poweroff"}, 2_000_000))

    def test_refuses_a_running_vm(self):
        self.assertIn("not powered off", install_windows.reason_not_to_install({"VMState": "running"}, 0))

    def test_refuses_a_vm_with_snapshots(self):
        info = {"VMState": "poweroff", "SnapshotName": "clean-baseline"}
        self.assertIn("snapshots", install_windows.reason_not_to_install(info, 0))

    def test_refuses_a_used_disk(self):
        self.assertIn("not empty", install_windows.reason_not_to_install({"VMState": "poweroff"}, 20 * 1024**3))

    def test_passwords_are_created_once_and_kept(self):
        path = self.folder / "secrets" / "vm.env"
        first = install_windows.load_passwords(path)
        self.assertEqual(set(first), {"labadmin", "labuser"})
        self.assertNotEqual(first["labadmin"], first["labuser"])
        self.assertEqual(first, install_windows.load_passwords(path))


class SupportSetupTests(unittest.TestCase):
    def test_home_network_is_hidden_but_lab_addresses_stay(self):
        report = ("   Connection-specific DNS Suffix  . : myprovider.net\n"
                  "   IPv4 Address. . . : 10.0.2.15(Preferred)\n   DNS Servers . . . : 192.168.1.1\n")
        hidden = set_up_support.hide_home_network(report)
        self.assertNotIn("myprovider", hidden)
        self.assertNotIn("192.168", hidden)
        self.assertIn("10.0.2.15", hidden)


class FinishWindowsTests(TempFolderTest):
    def grade(self, answers):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            return finish_windows.grade(answers), output.getvalue()

    def test_all_expected_answers_pass(self):
        passed, output = self.grade([expected for _, _, expected in finish_windows.CHECKS])
        self.assertTrue(passed)
        self.assertNotIn("FAIL", output)

    def test_one_wrong_answer_fails(self):
        answers = [expected for _, _, expected in finish_windows.CHECKS]
        answers[-1] = "False"
        passed, output = self.grade(answers)
        self.assertFalse(passed)
        self.assertEqual(output.count("FAIL"), 1)

    def test_missing_answers_are_an_error(self):
        with self.assertRaises(RuntimeError):
            self.grade(["True"])

    def test_saves_any_number_of_lines_before_done(self):
        output = self.folder / "output.txt"
        for code, expected in [("", ["DONE"]), ("'True'", ["True", "DONE"]), ("'a'\n'b'", ["a", "b", "DONE"])]:
            with self.subTest(code=code):
                subprocess.run(["powershell", "-NoProfile", "-Command", finish_windows.save_output(code, str(output))],
                               check=True)
                self.assertEqual(output.read_text(encoding="ascii").splitlines(), expected)


class StartAsAdminTests(TempFolderTest):
    """A slow VM can lose the first letters typed into the Run box."""

    def start(self, replies: list[str]) -> list:
        guest = finish_windows.Guest("vm", self.folder, "made-up")
        guest.cmd = mock.Mock(side_effect=[(0, reply) for reply in replies])
        with mock.patch.object(finish_windows, "vbox") as vbox, mock.patch.object(finish_windows.time, "sleep"):
            guest.start_as_admin("script.ps1", "started.txt")
        return [call for call in vbox.call_args_list if "keyboardputstring" in call.args]

    def test_types_once_when_it_starts(self):
        self.assertEqual(len(self.start(["STARTED"])), 1)

    def test_types_again_when_the_first_try_is_lost(self):
        self.assertEqual(len(self.start([""] * 10 + ["STARTED"])), 2)

    def test_presses_yes_again_when_the_prompt_is_late(self):
        guest = finish_windows.Guest("vm", self.folder, "made-up")
        guest.cmd = mock.Mock(side_effect=[(0, "")] * 4 + [(0, "STARTED")])
        with mock.patch.object(finish_windows, "vbox") as vbox, mock.patch.object(finish_windows.time, "sleep"):
            guest.start_as_admin("script.ps1", "started.txt")
        yes_presses = [c for c in vbox.call_args_list if c.args[-4:] == tuple(finish_windows.KEYS_ALT_Y.split())]
        self.assertEqual(len(yes_presses), 2)

    def test_a_hung_guest_command_times_out(self):
        guest = finish_windows.Guest("vm", self.folder, "made-up")
        with mock.patch.object(finish_windows.subprocess, "run",
                               side_effect=finish_windows.subprocess.TimeoutExpired("VBoxManage", 120)):
            self.assertEqual(guest.cmd("ver")[0], 1)

    def test_gives_up_after_three_tries(self):
        with self.assertRaisesRegex(RuntimeError, "did not open"):
            self.start([""] * 30)


class InjectFaultTests(unittest.TestCase):
    """Uses a pretend VM that replies with the answers we give it."""

    def run_script(self, *arguments: str, replies: list[list[str]], ticket: str = "T-001",
                   rdp: tuple[bool, ...] = ()) -> tuple[int, list[str]]:
        guest = mock.Mock()
        guest.run_as_admin.side_effect = replies
        with mock.patch.object(inject_fault, "Guest", return_value=guest), \
                mock.patch.object(inject_fault, "load_passwords", return_value={"labadmin": "made-up"}), \
                mock.patch.object(inject_fault, "rdp_answers", side_effect=rdp), \
                mock.patch.object(sys, "argv", ["inject_fault.py", ticket, *arguments]), \
                contextlib.redirect_stdout(io.StringIO()):
            code = inject_fault.main()
        return code, [call.args[0] for call in guest.run_as_admin.call_args_list]

    healthy = ["True"] * 3
    broken = ["True", "True", "False", "False"]

    def test_leaves_the_pc_broken(self):
        code, steps = self.run_script(replies=[self.healthy, self.broken])
        self.assertEqual((code, len(steps)), (0, 2))

    def test_breaks_both_dns_servers(self):
        _, steps = self.run_script(replies=[self.healthy, self.broken])
        for address in inject_fault.BAD_DNS:
            self.assertIn(address, steps[1])

    def test_changes_nothing_on_an_unhealthy_pc(self):
        code, steps = self.run_script(replies=[["True", "False", "False"]])
        self.assertEqual((code, len(steps)), (1, 1))
        self.assertNotIn("Set-DnsClientServerAddress", steps[0])

    def test_undoes_a_fault_that_did_not_work(self):
        code, steps = self.run_script(replies=[self.healthy, ["True"] * 4, self.healthy])
        self.assertEqual(code, 1)
        self.assertIn("-ResetServerAddresses", steps[2])

    def test_test_mode_undoes_the_fault(self):
        code, steps = self.run_script("--test", replies=[self.healthy, self.broken, self.healthy])
        self.assertEqual(code, 0)
        self.assertIn("-ResetServerAddresses", steps[2])

    rdp_healthy = ["True", "Running", "True"]
    rdp_broken = ["False", "Running", "True"]

    def test_remote_desktop_fault_is_left_in_place(self):
        code, steps = self.run_script(ticket="T-002", replies=[self.rdp_healthy, self.rdp_broken], rdp=(True, False))
        self.assertEqual((code, len(steps)), (0, 2))
        self.assertIn("Disable-NetFirewallRule", steps[1])

    def test_undoes_the_fault_if_remote_desktop_still_answers(self):
        code, steps = self.run_script(ticket="T-002", replies=[self.rdp_healthy, self.rdp_broken, self.rdp_healthy],
                                      rdp=(True, True, True))
        self.assertEqual(code, 1)
        self.assertIn("Enable-NetFirewallRule", steps[2])

    spooler_healthy = ["Running", "Automatic", "True", "True"]

    def test_print_spooler_fault_is_left_in_place(self):
        code, steps = self.run_script(ticket="T-003",
                                      replies=[self.spooler_healthy, ["Stopped", "Disabled", "False", "True"]])
        self.assertEqual((code, len(steps)), (0, 2))
        self.assertIn("Stop-Service Spooler", steps[1])

    def test_undoes_the_fault_if_the_spooler_is_not_disabled(self):
        code, steps = self.run_script(ticket="T-003",
                                      replies=[self.spooler_healthy, ["Stopped", "Automatic", "False", "True"],
                                               self.spooler_healthy])
        self.assertEqual(code, 1)
        self.assertIn("Start-Service Spooler", steps[2])

    account_healthy = ["True", "False", "True"]

    def test_disabled_account_fault_is_left_in_place(self):
        code, steps = self.run_script(ticket="T-004", replies=[self.account_healthy, ["False", "False", "True"]])
        self.assertEqual((code, len(steps)), (0, 2))
        self.assertIn("Disable-LocalUser labuser", steps[1])

    def test_undoes_the_fault_if_the_admin_account_is_off_too(self):
        code, steps = self.run_script(ticket="T-004", replies=[self.account_healthy, ["False", "False", "False"],
                                                               self.account_healthy])
        self.assertEqual(code, 1)
        self.assertIn("Enable-LocalUser labuser", steps[2])

    def test_runaway_processes_are_left_running(self):
        code, steps = self.run_script(ticket="T-005", replies=[["0", "True"], [str(inject_fault.HOG_COUNT), "True", "True"]])
        self.assertEqual((code, len(steps)), (0, 2))
        self.assertIn("Start-Process powershell", steps[1])

    def test_stops_the_runaway_processes_if_they_are_not_busy(self):
        code, steps = self.run_script(ticket="T-005", replies=[["0", "True"], [str(inject_fault.HOG_COUNT), "False", "True"], ["0", "True"]])
        self.assertEqual(code, 1)
        self.assertIn("Stop-Process", steps[2])


class ExportTicketsTests(unittest.TestCase):
    """Pretends to be docker, so GLPI doesn't need to run."""

    def export(self, returncode: int = 0, stdout: str = "", stderr: str = "") -> tuple[str, str]:
        reply = subprocess.CompletedProcess([], returncode, stdout, stderr)
        with mock.patch.object(export_tickets.subprocess, "run", return_value=reply) as run:
            text = export_tickets.export()
        return text, run.call_args.kwargs["input"]

    def test_skips_the_setup_tickets_and_keeps_the_csv(self):
        text, php = self.export(stdout='"ID";"Title"\n"3";"Websites won\'t load"\n')
        self.assertIn("'value' => '>2'", php)
        self.assertIn("2, 1, 14, 7, 3, 12, 15, 17, 16, 18, 82", php)
        self.assertTrue(text.startswith('"ID"'))

    def test_cookie_warnings_are_ignored(self):
        text, _ = self.export(stdout="x", stderr="PHP Warning:  session_regenerate_id(): headers already sent")
        self.assertEqual(text, "x")

    def test_fails_loudly_on_a_real_error(self):
        with self.assertRaisesRegex(RuntimeError, "export failed"):
            self.export(returncode=1, stderr="no jeremiah.tech account")

    def test_fails_when_nothing_comes_back(self):
        with self.assertRaisesRegex(RuntimeError, "export failed"):
            self.export(stdout="")


FAILED_SIGNIN_XML = """<Events>
<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><EventID>4625</EventID>
<TimeCreated SystemTime='2026-12-17T23:01:02.1234567Z'/></System><EventData>
<Data Name='TargetUserName'>labuser</Data><Data Name='LogonType'>3</Data><Data Name='IpAddress'>10.0.2.2</Data>
</EventData></Event>
</Events>"""


class FakeGlpi:
    """Pretends to be GLPI. Set reachable = False to pretend the network is down."""

    def __init__(self):
        self.reachable, self.tickets, self.closed = True, {}, set()

    def __call__(self):
        return self

    def __enter__(self):
        if not self.reachable:
            raise OSError("no route to GLPI")
        return self

    def __exit__(self, *_):
        pass

    def open_ticket(self, fields):
        ticket_id = len(self.tickets) + 100
        self.tickets[ticket_id] = fields
        return ticket_id

    def is_open(self, ticket_id):
        return ticket_id not in self.closed


class PcMonitorTests(unittest.TestCase):
    def setUp(self):
        self.broken = set()  # which fake problems are happening right now
        self.glpi, self.lines = FakeGlpi(), []
        self.monitor = pc_monitor.Monitor([self.fake_check("dns"), self.fake_check("spooler")], self.glpi,
                                          pc_monitor.State(), self.lines.append, report=lambda: "report",
                                          pc_name="USER-PC01")

    def fake_check(self, key):
        def check(state=None):
            if key in self.broken:
                return pc_monitor.Problem(key, f"{key} is broken", "Network", "KB-001", "details")
        check.__name__ = f"check_{key}"
        return check

    def rounds(self, count):
        for _ in range(count):
            self.monitor.round()

    def test_a_short_blip_opens_nothing(self):
        self.broken = {"dns"}
        self.rounds(1)
        self.broken = set()
        self.rounds(3)
        self.assertEqual(self.glpi.tickets, {})

    def test_twice_in_a_row_opens_one_ticket(self):
        self.broken = {"dns"}
        self.rounds(2)
        self.assertEqual(len(self.glpi.tickets), 1)
        ticket = self.glpi.tickets[100]
        self.assertEqual((ticket["itilcategories_id"], ticket["urgency"]), (6, 3))
        self.assertIn("knowbaseitem.form.php?id=1", ticket["content"])
        self.assertNotIn("_problem", ticket)

    def test_no_duplicate_while_the_ticket_is_open(self):
        self.broken = {"dns"}
        self.rounds(10)
        self.assertEqual(len(self.glpi.tickets), 1)

    def test_a_new_ticket_after_the_old_one_is_solved(self):
        self.broken = {"dns"}
        self.rounds(2)
        self.glpi.closed.add(100)
        self.rounds(3)
        self.assertEqual(len(self.glpi.tickets), 2)

    def test_tickets_wait_while_glpi_is_down_then_go_once(self):
        self.glpi.reachable = False
        self.broken = {"dns", "spooler"}
        self.rounds(5)
        self.assertEqual((self.glpi.tickets, len(self.monitor.state.queue)), ({}, 2))
        self.glpi.reachable = True
        self.rounds(3)
        self.assertEqual(len(self.glpi.tickets), 2)
        self.assertEqual(self.monitor.state.queue, [])

    def test_a_broken_check_does_not_stop_the_others(self):
        def crashes(state=None):
            raise OSError("access denied")
        self.monitor.checks.insert(0, crashes)
        self.broken = {"spooler"}
        self.rounds(2)
        self.assertEqual(len(self.glpi.tickets), 1)
        self.assertTrue(any("crashes failed" in line for line in self.lines))

    def test_state_survives_a_restart(self):
        self.broken = {"dns"}
        self.rounds(2)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            self.monitor.state.save(path)
            self.monitor.state = pc_monitor.State.load(path)
        self.rounds(3)
        self.assertEqual(len(self.glpi.tickets), 1)

    def test_reads_failed_signins_from_the_security_log(self):
        self.assertEqual(pc_monitor.parse_failed_signins(FAILED_SIGNIN_XML),
                         [{"user": "labuser", "source": "10.0.2.2", "logon_type": "3", "time": "2026-12-17T23:01:02"}])
        self.assertEqual(pc_monitor.parse_failed_signins("<Events/>"), [])

    def test_five_failed_signins_become_a_soc_ticket(self):
        tries = pc_monitor.parse_failed_signins(FAILED_SIGNIN_XML) * 5
        problem = pc_monitor.brute_force(tries)
        self.assertTrue(problem.soc)
        self.assertIn("T1110", problem.details)
        ticket = pc_monitor.build_ticket(problem, "now", "USER-PC01", "http://localhost:8080", "report")
        self.assertEqual(ticket["urgency"], 5)
        self.assertTrue(ticket["name"].startswith("[SOC]"))
        self.assertIn("escalate to the SOC", ticket["content"])

    def test_failed_signins_already_reported_are_not_counted_again(self):
        tries = pc_monitor.parse_failed_signins(FAILED_SIGNIN_XML) * 5
        newest = pc_monitor.brute_force(tries).newest
        self.assertIsNone(pc_monitor.brute_force(tries, since=newest))
        later = [dict(t, time="2026-12-17T23:30:00") for t in tries]
        self.assertIsNotNone(pc_monitor.brute_force(tries + later, since=newest))

    def test_the_monitor_remembers_which_signins_it_reported(self):
        problem = pc_monitor.brute_force(pc_monitor.parse_failed_signins(FAILED_SIGNIN_XML) * 5)
        self.monitor.checks = [lambda state=None: problem]
        self.rounds(2)
        self.assertEqual(self.monitor.state.reported_until, {"brute-force": "2026-12-17T23:01:02"})

    def test_four_failed_signins_are_not_enough(self):
        self.assertIsNone(pc_monitor.brute_force(pc_monitor.parse_failed_signins(FAILED_SIGNIN_XML) * 4))

    def test_busiest_process_skips_itself_and_defender(self):
        before = {1: ("python.exe", 0.0), 2: ("MsMpEng.exe", 0.0), 3: ("powershell.exe", 0.0)}
        after = {1: ("python.exe", 5.0), 2: ("MsMpEng.exe", 5.0), 3: ("powershell.exe", 4.9)}
        percent, pid, name = pc_monitor.busiest_process(before, after, 5.0, ignore_pid=1)
        self.assertEqual((round(percent), pid, name), (98, 3, "powershell.exe"))

    def test_report_text_cannot_inject_html(self):
        problem = pc_monitor.Problem("cpu", "slow", "Performance", "KB-005", "<script>alert(1)</script>")
        ticket = pc_monitor.build_ticket(problem, "now", "PC", "http://localhost:8080", "<b>")
        self.assertNotIn("<script>", ticket["content"])
        self.assertIn("&lt;script&gt;", ticket["content"])

    def test_reads_settings_and_skips_comments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "monitor.env"
            path.write_text("# lab only\nGLPI_APP_TOKEN = made-up\n", encoding="utf-8")
            self.assertEqual(pc_monitor.load_settings(path), {"GLPI_APP_TOKEN": "made-up"})


if __name__ == "__main__":
    unittest.main()
