"""Guest release regression tests. Run with python -B -m unittest discover -s src."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import ec2_idle


TOPIC = "arn:aws:sns:us-east-1:123456789012:test"
CONTEXT = {"instance_id": "i-test", "region": "us-east-1", "role": "test"}


class GuestReleaseTests(unittest.TestCase):
    def enter(self, manager):
        self.addCleanup(manager.__exit__, None, None, None)
        return manager.__enter__()

    def setUp(self):
        self.folder = Path(self.enter(TemporaryDirectory()))
        self.state = self.folder / "state.json"
        self.cpu = self.folder / "watch.json"
        self.stop = self.enter(patch.object(ec2_idle, "stop_instance"))
        self.context = self.enter(patch.object(ec2_idle, "instance_context", return_value=CONTEXT))
        self.aws = self.enter(patch.object(ec2_idle, "aws_call"))
        self.clock = self.enter(patch.object(ec2_idle.time, "monotonic"))
        self.output = self.enter(redirect_stdout(StringIO()))
        self.errors = self.enter(redirect_stderr(StringIO()))
        self.enter(patch.object(ec2_idle, "remote_sessions", return_value=0))
        self.enter(patch.object(ec2_idle, "ssh_session", return_value=False))
        self.real_ssh_login_since = ec2_idle.ssh_login_since
        self.enter(patch.object(ec2_idle, "ssh_login_since", return_value=False))
        self.enter(patch.object(ec2_idle, "ssm_session", return_value=False))
        self.enter(patch.object(ec2_idle, "idle_lock_busy", return_value=None))
        self.env = {"WARN_MINUTES": "1", "STOP_MINUTES": "2", "MONTHLY_EMAIL": "off"}

    def tick(self, now, **env):
        self.clock.return_value = now
        ec2_idle.watch(ec2_idle.load_config(dict(self.env, **env)), self.state)

    def agent(self, cpu):
        return [{"group": "agents", "name": "codex server", "key": "1:100",
                 "age": 600, "cpu": cpu * ec2_idle.CLK_TCK}]

    def test_first_busy_sample_at_deadline_gets_one_more_scheduled_check(self):
        with patch.object(ec2_idle, "watch_scan") as scan:
            scan.return_value = self.agent(0)
            for stamp in (1000, 1060):
                self.tick(stamp, WATCH="agents")
            scan.return_value = self.agent(1)
            self.tick(1120, WATCH="agents")
            self.stop.assert_not_called()
            self.assertEqual(scan.call_count, 3)
            self.assertTrue(ec2_idle.load(self.cpu)["busy:1:100"])

            scan.return_value = self.agent(2)
            self.tick(1180, WATCH="agents")
            self.assertEqual(ec2_idle.load(self.state), {})
            scan.return_value = self.agent(2)
            self.tick(1240, WATCH="agents")
            self.assertEqual(ec2_idle.load(self.state)["since"], 1240)
            self.stop.assert_not_called()

    def test_final_check_never_records_a_second_cpu_sample(self):
        with patch.object(ec2_idle, "watch_scan", side_effect=[
                self.agent(0), self.agent(1), self.agent(1), self.agent(2)]):
            for stamp in (1000, 1060, 1120):
                self.tick(stamp, WATCH="agents")
            self.stop.assert_not_called()
            self.assertEqual(ec2_idle.load(self.cpu), {"1:100": ec2_idle.CLK_TCK})
            self.assertEqual(ec2_idle.load(self.state)["since"], 1000)

    def test_quiet_check_after_tentative_activity_can_stop(self):
        with patch.object(ec2_idle, "watch_scan", side_effect=[
                self.agent(0), self.agent(0), self.agent(1), self.agent(1), self.agent(1)]):
            for stamp in (1000, 1060, 1120):
                self.tick(stamp, WATCH="agents")
            self.stop.assert_not_called()
            self.tick(1180, WATCH="agents")
        self.stop.assert_called_once_with(CONTEXT)

    def test_agent_server_first_seen_on_final_check_defers_shutdown(self):
        ec2_idle.record(self.state, {"since": 1000, "last": 1060, "warned": 1060})
        with patch.object(ec2_idle, "watch_scan", side_effect=[[], self.agent(1)]):
            self.tick(1120, WATCH="agents")
        self.stop.assert_not_called()
        self.assertEqual(ec2_idle.load(self.cpu), {})

    def test_short_ssh_login_during_probe_is_seen_on_next_check(self):
        ec2_idle.record(self.state, {"since": 1000, "last": 1100, "warned": 1060})
        login = []

        def run_probe(*args, **kwargs):
            if not login:
                login.append(1111)
                self.clock.return_value = 1112
            return subprocess.CompletedProcess(args, 1)

        with patch.object(ec2_idle, "run", side_effect=run_probe), \
                patch.object(ec2_idle, "ssh_login_since", side_effect=lambda cutoff: bool(login and login[0] > cutoff)):
            self.tick(1110, WORK_PROBE="/fixture")
            self.tick(1172, WORK_PROBE="/fixture")
        self.stop.assert_not_called()
        self.assertEqual(ec2_idle.load(self.state), {})

    def test_login_during_final_probe_prevents_shutdown(self):
        ec2_idle.record(self.state, {"since": 1000, "last": 1060, "warned": 1060})
        login = []
        probes = []

        def run_probe(*args, **kwargs):
            probes.append(args)
            if len(probes) == 2:
                login.append(1121)
                self.clock.return_value = 1122
            return subprocess.CompletedProcess(args, 1)

        with patch.object(ec2_idle, "run", side_effect=run_probe), \
                patch.object(ec2_idle, "ssh_login_since", side_effect=lambda cutoff: bool(login and login[0] > cutoff)):
            self.tick(1120, WORK_PROBE="/fixture")
        self.assertEqual(len(probes), 2)
        self.stop.assert_not_called()
        self.assertEqual(ec2_idle.load(self.state), {})

    def test_journal_timeout_restarts_idle_clock(self):
        ec2_idle.record(self.state, {"since": 1000, "last": 1100, "ssh_since": 1100, "warned": 1060})
        with patch.object(ec2_idle, "ssh_login_since", self.real_ssh_login_since), \
                patch.object(ec2_idle, "run", side_effect=subprocess.TimeoutExpired(["journalctl"], 5)):
            with self.assertRaises(subprocess.TimeoutExpired):
                self.tick(1110)
            self.assertEqual(ec2_idle.load(self.state), {})
            self.tick(1170)
        self.stop.assert_not_called()
        self.assertEqual(ec2_idle.load(self.state)["since"], 1170)

    def test_delayed_tick_still_sees_login_during_final_probe(self):
        ec2_idle.record(self.state, {"since": 800, "last": 1030, "ssh_since": 1000, "warned": 1000})
        calls = []

        def run(*args, **kwargs):
            if args[0] == "journalctl":
                messages = '{"_UID":"0","_EXE":"/usr/sbin/sshd","MESSAGE":"Accepted publickey",' \
                           '"__MONOTONIC_TIMESTAMP":"1300000000"}' if len(calls) == 2 else ""
                return subprocess.CompletedProcess(args, 0, messages, "")
            calls.append(args)
            if len(calls) == 2:
                self.clock.return_value = 1301
            return subprocess.CompletedProcess(args, 1)

        with patch.object(ec2_idle, "ssh_login_since", self.real_ssh_login_since), \
                patch.object(ec2_idle, "run", side_effect=run):
            self.tick(1299, WORK_PROBE="/fixture")
        self.assertEqual(len(calls), 2)
        self.stop.assert_not_called()
        self.assertEqual(ec2_idle.load(self.state), {})

    def test_malformed_topic_fails_standalone_check(self):
        self.stop.side_effect = ec2_idle.AwsError("DryRunOperation", "OK")
        with patch.dict(os.environ, dict(self.env, SNS_TOPIC_ARN="arn:aws:sns"), clear=True), \
                patch.object(ec2_idle, "idle_lock_self_test", return_value=None), \
                patch.object(ec2_idle, "idle_locks", return_value=[]):
            self.assertEqual(ec2_idle.main(["--check"]), 1)
        self.assertIn("SNS_TOPIC_ARN", self.output.getvalue())
        self.aws.assert_not_called()

    def test_malformed_topic_spends_the_retry_budget_and_allows_a_stop(self):
        with patch.dict(os.environ, dict(self.env, SNS_TOPIC_ARN="arn:aws", WARN_RETRIES="2",
                                        RUNTIME_DIRECTORY=str(self.folder), STATE_DIRECTORY=str(self.folder)),
                        clear=True):
            self.clock.return_value = 1000
            ec2_idle.main([])
            self.clock.return_value = 1060
            with self.assertRaisesRegex((RuntimeError, ValueError), "SNS topic ARN"):
                ec2_idle.main([])
            self.clock.return_value = 1120
            ec2_idle.main([])
            self.clock.return_value = 1180
            ec2_idle.main([])
        self.stop.assert_called_once_with(CONTEXT)
        self.aws.assert_not_called()
        self.assertIn("Warning email failed 2 times", self.errors.getvalue())

    def test_delay_preserves_stop_marker_until_confirmed_activity(self):
        def tick(now):
            self.tick(now, SNS_TOPIC_ARN=TOPIC)

        for stamp in (1000, 1060, 1120, 1500, 1560, 1720):
            tick(stamp)
        self.assertEqual(self.stop.call_count, 2)
        self.assertEqual(self.aws.call_count, 2)  # warning and stopped, before the stop retry
        self.assertEqual(sum(ec2_idle.load(self.folder / "health.json")["stops"].values()), 1)
        with patch.object(ec2_idle, "remote_sessions", return_value=1):
            tick(1780)
        for stamp in (1840, 1900, 1960):
            tick(stamp)
        self.assertEqual(sum(ec2_idle.load(self.folder / "health.json")["stops"].values()), 2)
        self.assertEqual(self.aws.call_count, 3)

    def test_activity_after_a_gap_allows_a_new_stop_notification(self):
        def tick(now):
            self.tick(now, SNS_TOPIC_ARN=TOPIC)

        for stamp in (1000, 1060, 1120, 1500):
            tick(stamp)
        self.assertEqual(ec2_idle.load(self.state)["stop_requested"], 1120)
        with patch.object(ec2_idle, "remote_sessions", return_value=1):
            tick(1560)
        for stamp in (1620, 1680, 1740):
            tick(stamp)
        self.assertEqual(sum(ec2_idle.load(self.folder / "health.json")["stops"].values()), 2)
        self.assertEqual(self.aws.call_count, 3)

    def test_probe_error_after_stop_does_not_hide_the_next_cycle(self):
        def tick(now):
            self.tick(now, SNS_TOPIC_ARN=TOPIC)

        for stamp in (1000, 1060, 1120):
            tick(stamp)
        with patch.object(ec2_idle, "remote_sessions", side_effect=RuntimeError("check failed")):
            with self.assertRaisesRegex(RuntimeError, "check failed"):
                tick(1180)
        with patch.object(ec2_idle, "remote_sessions", return_value=1):
            tick(1240)
        for stamp in (1300, 1360, 1420):
            tick(stamp)
        self.assertEqual(self.stop.call_count, 2)
        self.assertEqual(sum(ec2_idle.load(self.folder / "health.json")["stops"].values()), 2)
        self.assertEqual(self.aws.call_count, 3)

    def test_counts_a_stop_even_with_no_email_configured(self):
        for stamp in (1000, 1060, 1120):
            self.tick(stamp)
        self.assertEqual(sum(ec2_idle.load(self.folder / "health.json")["stops"].values()), 1)

    def test_dry_run_uses_the_idle_logic_and_only_the_requested_state_dir(self):
        live = self.folder / "live"
        live.mkdir()
        dry = self.folder / "simulation"
        live_state = live / "state.json"
        ec2_idle.record(live_state, {"unchanged": True})
        with patch.dict(os.environ, dict(self.env, SNS_TOPIC_ARN=TOPIC, RUNTIME_DIRECTORY=str(live),
                                        STATE_DIRECTORY=str(live)), clear=True):
            for stamp in (1000, 1060, 1120):
                self.clock.return_value = stamp
                self.assertEqual(ec2_idle.main(["--dry-run", str(dry)]), 0)
        self.assertEqual(ec2_idle.load(dry / "state.json")["stop_requested"], 1120)
        self.assertEqual(ec2_idle.load(live_state), {"unchanged": True})
        self.assertEqual(list(live.iterdir()), [live_state])
        self.assertIn("DRY RUN", self.output.getvalue())
        self.assertIn("StopInstances", self.output.getvalue())
        self.stop.assert_not_called()
        self.context.assert_not_called()
        self.aws.assert_not_called()

    def test_dry_run_rejects_a_symlink_to_live_state(self):
        live = self.folder / "live"
        live.mkdir()
        alias = self.folder / "alias"
        alias.symlink_to(live, target_is_directory=True)
        with patch.dict(os.environ, dict(self.env, RUNTIME_DIRECTORY=str(live)), clear=True):
            with self.assertRaises(SystemExit) as error:
                ec2_idle.main(["--dry-run", str(alias)])
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(list(live.iterdir()), [])


class InstallerReleaseTests(unittest.TestCase):
    def test_install_report_checks_the_effective_timer_mode(self):
        source = Path(__file__).resolve().parent
        script = (source / "install_guest.sh").read_text(encoding="utf-8")
        report = script.rsplit("installing=0\n", 1)[1]
        command = "ExecStart={ argv[]=/usr/bin/python3 /usr/local/sbin/ec2_idle.py"
        for settings, expected in (
                (command + " --dry-run /run/ec2-idle/dry-run ; }\nIPAddressDeny=0.0.0.0/0 ::/0",
                 "Automatic shutdown is off"),
                (command + " ; }\nIPAddressDeny=0.0.0.0/0 ::/0", "outbound network restrictions"),
                (command + " ; }\nIPAddressDeny=", "Timer mode: live.")):
            with self.subTest(expected=expected):
                result = subprocess.run(["bash", "-c", '''
root() { printf '%s' "$settings"; }
warn=30 stop=45 topic= wake_url= watch= monthly=off warn_email_gap=60 settings=$1
''' + report, "_", settings], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    universal_newlines=True, check=True)
                self.assertIn(expected, result.stdout)

    def test_reinstall_preserves_warning_settings(self):
        source = Path(__file__).resolve().parent
        script = (source / "install_guest.sh").read_text(encoding="utf-8")
        settings = script[script.index("old_topic=$(previous SNS_TOPIC_ARN)"):script.index(
            "# WATCH is empty")]
        render = script[script.index('sed -e "s|^WARN_MINUTES'):script.index(
            'sed "s|^ExecStart')]
        result = subprocess.run(["bash", "-c", '''
previous() {
    case $1 in
        WARN_RETRIES) echo 7 ;;
        WARN_EMAIL_GAP_MINUTES) echo 125 ;;
    esac
}
warn_given= stop_given= set_topic=0 set_wake=0 set_name=0 set_probe=0
set_watch=0 set_watch_hours=0 set_monthly=0 conf=/dev/stdout
''' + settings + render], cwd=str(source), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, check=True)
        self.assertIn("WARN_RETRIES=7", result.stdout)
        self.assertIn("WARN_EMAIL_GAP_MINUTES=125", result.stdout)
