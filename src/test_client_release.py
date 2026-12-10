"""Wake client regressions, with local substitutes for network calls."""

import ast
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

import ec2_up


class SshWakeTests(unittest.TestCase):
    def setUp(self):
        self.args = SimpleNamespace(url="https://wake.example", host=None, pin="k", timeout=30,
                                    no_wake=False, port=22, private_ip=False)

    def test_polls_status_after_the_start_is_accepted_and_reports_a_stop(self):
        replies = [(409, {"state": "stopping", "startAccepted": False}),
                   (202, {"state": "pending", "startAccepted": True})]
        replies.extend([(200, {"state": "stopped"})] * 4)
        with patch.object(ec2_up, "call", side_effect=replies) as request, \
                patch.object(ec2_up.time, "sleep"), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "stopped"):
                ec2_up.wait_for_ssh(self.args)
        self.assertEqual([call[0][1] for call in request.call_args_list], ["wake", "wake"] + ["status"] * 4)

    def test_two_old_stopped_statuses_after_start_do_not_abort_ssh(self):
        replies = [(202, {"state": "pending", "startAccepted": True}),
                   (200, {"state": "stopped"}),
                   (200, {"state": "stopped"}),
                   (200, {"state": "running", "publicIp": "192.0.2.10"})]
        connection = Mock()
        with patch.object(ec2_up, "call", side_effect=replies) as request, \
                patch.object(ec2_up, "connect", return_value=connection), \
                patch.object(ec2_up.time, "sleep"), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ec2_up.wait_for_ssh(self.args), ("192.0.2.10", connection))
        self.assertEqual([call[0][1] for call in request.call_args_list], ["wake"] + ["status"] * 3)

    def test_fast_probe_uses_overall_budget_and_exhaustion_skips_the_wake_request(self):
        self.args.host = "203.0.113.5"
        self.args.timeout = 1
        clock = [0]

        def connect(address, timeout):
            clock[0] += timeout
            raise TimeoutError("TCP probe timed out")

        with patch.object(ec2_up.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(ec2_up.socket, "create_connection", side_effect=connect), \
                patch.object(ec2_up.urllib.request, "urlopen") as urlopen:
            with self.assertRaisesRegex(RuntimeError, "not reachable after 1 seconds"):
                ec2_up.wait_for_ssh(self.args)
        self.assertEqual(clock[0], 1)
        urlopen.assert_not_called()

    def test_remaining_time_caps_http_tcp_and_poll_sleep(self):
        self.args.timeout = 2
        clock, budgets = [0], []

        def urlopen(request, timeout):
            budgets.append(("http", timeout))
            clock[0] += 1
            response = Mock(status=200)
            response.read.return_value = b'{"state":"running","publicIp":"192.0.2.10"}'
            context = MagicMock()
            context.__enter__.return_value = response
            return context

        def connect(address, timeout):
            budgets.append(("tcp", timeout))
            clock[0] += 0.5
            raise ConnectionRefusedError("sshd is starting")

        def sleep(duration):
            budgets.append(("sleep", duration))
            clock[0] += duration

        with patch.object(ec2_up.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(ec2_up.time, "sleep", side_effect=sleep), \
                patch.object(ec2_up.urllib.request, "urlopen", side_effect=urlopen), \
                patch.object(ec2_up.socket, "create_connection", side_effect=connect):
            with self.assertRaisesRegex(RuntimeError, "not reachable after 2 seconds"):
                ec2_up.wait_for_ssh(self.args)
        self.assertEqual(budgets, [("http", 2), ("tcp", 1), ("sleep", 0.5)])


@unittest.skipUnless(shutil.which("node"), "Node is unavailable for the browser script test")
class BrowserWakeTests(unittest.TestCase):
    def browser_script(self):
        module = ast.parse(Path(__file__).with_name("wake_ec2.py").read_text(encoding="utf-8"))
        page = next(ast.literal_eval(node.value) for node in module.body if isinstance(node, ast.Assign)
                    and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "PAGE")
        return page.split("<script>", 1)[1].split("</script>", 1)[0]

    def browser_setup(self):
        return """
const nodes = new Map();
global.document = {
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, {
      value: 'k',
      addEventListener(event, handler) { this[event] = handler; },
      appendChild() {},
    });
    return nodes.get(id);
  },
  createElement() { return {}; },
};
global.location = {pathname: '/', hash: ''};
global.navigator = {};
"""

    def exercise(self, status_replies):
        setup = self.browser_setup() + """
const requests = [];
const replies = [
  {state: 'stopping', startAccepted: false},
  {state: 'pending', startAccepted: true},
  ...STATUS_REPLIES,
];
global.fetch = async (_url, options) => {
  requests.push(JSON.parse(options.body).action);
  const data = replies.shift();
  if (!data) throw new Error('Unexpected polling');
  return {ok: true, json: async () => data};
};
let next;
global.clearTimeout = () => { next = null; };
global.setTimeout = (callback) => { next = callback; };
"""
        exercise = """
(async () => {
  await run('wake');
  for (let i = 0; next && i < 6; i++) await next();
  console.log(JSON.stringify([requests, $('state').textContent, $('detail').textContent]));
})();
"""
        setup = setup.replace("STATUS_REPLIES", json.dumps(status_replies))
        result = subprocess.run(["node"], input=setup + self.browser_script() + exercise,
                                universal_newlines=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=5)
        requests, state, detail = json.loads(result.stdout)
        self.assertEqual(requests, ["wake", "wake"] + ["status"] * len(status_replies))
        return state, detail

    def test_polls_status_after_acceptance_and_displays_the_later_stop(self):
        state, detail = self.exercise([{"state": "stopped"}] * 4)
        self.assertEqual(state, "Stopped")
        self.assertIn("Wake", detail)

    def test_continues_after_two_old_stopped_statuses_and_reaches_running(self):
        state, _ = self.exercise([{"state": "stopped"}, {"state": "stopped"},
                                  {"state": "running", "ready": True}])
        self.assertEqual(state, "Running")

    def test_auto_stop_row_formats_time_and_hides_on_stopped(self):
        script = """
const idle = [0, 40, 1040, 4800, 93600].map(remainingSeconds => ({state: 'idle', remainingSeconds}));
const statesToCheck = ['held', 'waiting', 'paused', 'dry-run', 'unavailable']
  .map(state => ({state}));
const labels = idle.concat(statesToCheck).map(autoStop => {
  show({state: 'running', autoStop: {...autoStop, checkedAgoSeconds: 65}});
  return [$('auto-stop').textContent, $('auto-stop-checked').textContent, $('auto-stop-row').hidden];
});
show({state: 'stopped'});
console.log(JSON.stringify([labels, $('auto-stop-row').hidden]));
"""
        result = subprocess.run(["node"], input=self.browser_setup() + self.browser_script() + script,
                                universal_newlines=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=5)
        labels, stopped_hidden = json.loads(result.stdout)
        expected = ["Stop check due", "Less than 1 min left", "About 18 min left",
                    "About 1 hr 20 min left", "About 1 day 2 hr left", "On hold · Activity detected",
                    "Waiting for the first idle check", "Paused", "Dry run", "Unavailable"]
        self.assertEqual([label[0] for label in labels], expected)
        self.assertTrue(all(label[1].startswith("Last checked ") and not label[2] for label in labels))
        self.assertTrue(stopped_hidden)

    def test_ip_is_visible_without_opening_the_facts_panel(self):
        script = """
const replies = [
  {state: 'running', publicIp: '192.0.2.10', privateIp: '10.0.0.1'},
  {state: 'running', privateIp: '10.0.0.1'},
  {state: 'stopped'},
];
const view = replies.map(data => {
  show(data);
  return [$('ip').textContent, $('ip-row').hidden, $('facts').hidden];
});
console.log(JSON.stringify(view));
"""
        result = subprocess.run(["node"], input=self.browser_setup() + self.browser_script() + script,
                                universal_newlines=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=5)
        self.assertEqual(json.loads(result.stdout), [
            ["192.0.2.10", False, True], ["10.0.0.1", False, True], ["", True, True],
        ])

    def test_reset_only_sends_the_request_after_confirmation(self):
        script = """
const prompts = [], requests = [];
let confirmed = false;
global.window = {confirm(message) { prompts.push(message); return confirmed; }};
global.fetch = async (_url, options) => {
  requests.push(JSON.parse(options.body).action);
  return {ok: true, json: async () => ({state: 'running', autoStop: {state: 'reset'}})};
};
(async () => {
  await $('reset').click();
  const cancelled = requests.slice();
  confirmed = true;
  await $('reset').click();
  console.log(JSON.stringify([cancelled, requests, prompts]));
})();
"""
        result = subprocess.run(["node"], input=self.browser_setup() + self.browser_script() + script,
                                universal_newlines=True, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=5)
        cancelled, requests, prompts = json.loads(result.stdout)
        self.assertEqual(cancelled, [])
        self.assertEqual(requests, ["reset"])
        self.assertEqual(len(prompts), 2)
        self.assertTrue(all("Reset the idle timer?" in prompt for prompt in prompts))
