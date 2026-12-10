"""Lambda Function URL for the PIN-protected EC2 wake, stop and status API."""

import base64
import hmac
import json
import math
import os
import time
import urllib.parse
import uuid

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ec2 = boto3.client("ec2")
ddb = boto3.client("dynamodb")
ssm = boto3.client("ssm", config=Config(connect_timeout=2, read_timeout=2,
                                        retries={"total_max_attempts": 1}))

POLL_SECONDS = 4
STOPPED_CONFIRM_CHECKS = 4
MAX_WAIT_SECONDS = 150
TEXT_WAKE_WAIT = 120
UPTIME_WAIT_SECONDS = 8
GUEST_STATUS_MAX_AGE = 150
ENDED = {"shutting-down", "terminated"}

HEADERS = {
    "cache-control": "no-store",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
}

HELP = """EC2 wake API

Wake and wait until ready (prints progress, IP and SSH command):
  curl -d pin=YOUR_PIN -d action=wake <WAKE_URL>

Status only:
  curl -d pin=YOUR_PIN <WAKE_URL>
  Add -d uptime=false to skip guest details while waiting for SSH.

Reset the idle countdown:
  curl -d pin=YOUR_PIN -d action=reset <WAKE_URL>

Stop the instance (ends running work):
  curl -d pin=YOUR_PIN -d action=stop -d confirm=true <WAKE_URL>

GET with Accept: application/json lists all JSON actions.
Options: wait=0-150 seconds (text wake default 120), format=text|json.
One-tap bookmark: <WAKE_URL>#YOUR_PIN
"""

INSTANCE_FIELDS = ["state", "ready", "publicIp", "privateIp", "sshUser", "ssh"]
API = {
    "request": {"method": "POST", "contentType": "application/json", "required": ["pin"],
                "defaultAction": "status"},
    "actions": {
        "status": {"optional": {"uptime": "false to skip guest details"},
                   "response": INSTANCE_FIELDS + ["uptimeSeconds", "autoStop"]},
        "wake": {"optional": {"wait": "0 to 150 seconds"}, "response": INSTANCE_FIELDS + ["startAccepted", "progress", "message"]},
        "reset": {"response": INSTANCE_FIELDS + ["uptimeSeconds", "autoStop", "message"]},
        "stop": {"required": {"confirm": True}, "response": ["state", "ready", "message"]},
    },
    "errors": ["error", "retryAfterSeconds"],
}

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wake EC2</title>
<style>
:root {
  color-scheme: light dark;
  --bg: #edf1f7; --surface: #ffffff; --panel: #f2f5fb; --tile: #ffffff;
  --text: #18223b; --muted: #52617a; --line: #d9e1ef; --field-line: #8291aa;
  --accent: #344bdf; --accent-hover: #293bbc; --on-accent: #ffffff;
  --ok: #0c684f; --ok-bg: #d5f3e8; --warn: #86500b; --warn-bg: #ffedcb;
  --bad: #a7234b; --bad-bg: #fce3ec;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #111725; --surface: #1c2437; --panel: #172031; --tile: #202a40;
    --text: #f3f5ff; --muted: #b5c2dc; --line: #37435b; --field-line: #8492af;
    --accent: #a9b4ff; --accent-hover: #c3caff; --on-accent: #151d43;
    --ok: #94f1d1; --ok-bg: #183d37; --warn: #ffd58f; --warn-bg: #442f1e;
    --bad: #ffb6cb; --bad-bg: #482337;
  }
}
* { box-sizing: border-box; }
[hidden] { display: none !important; }
body { margin: 0; color: var(--text); background: var(--bg);
  font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { width: min(100% - 32px, 896px); margin: clamp(24px, 8vh, 92px) auto; }
.shell { overflow: hidden; border: 1px solid var(--line); border-radius: 24px;
  background: var(--surface); box-shadow: 0 24px 64px #16254920; }
.hero { position: relative; overflow: hidden; padding: clamp(24px, 5vw, 44px);
  color: #ffffff; background: linear-gradient(125deg, #171c43, #2d398f 65%, #364eac); }
.hero::after { content: ""; position: absolute; right: -90px; top: -205px; width: 400px; height: 400px;
  border: 1px solid #ffffff32; border-radius: 50%; box-shadow: 0 0 0 30px #ffffff0e, 0 0 0 60px #ffffff09;
  pointer-events: none; }
h1, h2, p { margin: 0; }
h1 { position: relative; z-index: 1; font-size: clamp(2.25rem, 6vw, 3.5rem);
  line-height: 1.08; letter-spacing: -.04em; }
.hero p { position: relative; z-index: 1; margin-top: 10px; color: #e0e7ff; }
h2 { font-size: 1.2rem; letter-spacing: -.015em; }
.workspace { display: grid; grid-template-columns: minmax(0, .9fr) minmax(0, 1.1fr); }
form, .status-panel { min-width: 0; padding: clamp(22px, 4vw, 34px); }
.field-label { display: block; font-weight: 650; margin-bottom: 7px; }
.pin-field { position: relative; }
#pin { width: 100%; min-height: 50px; padding: 10px 54px 10px 14px; font: inherit; color: inherit;
  background: var(--surface); border: 1px solid var(--field-line); border-radius: 10px; }
#pin-toggle { position: absolute; inset-inline-end: 6px; top: 6px; width: 38px; min-height: 38px;
  padding: 0; color: var(--muted); background: transparent; }
#pin-toggle:hover, #pin-toggle[aria-pressed=true] { background: var(--panel); color: var(--text); }
.pin-eye { position: relative; display: block; width: 15px; height: 15px; margin: auto;
  border: 1.5px solid currentColor; border-radius: 75% 20%; transform: rotate(45deg); }
.pin-eye::after { content: ""; position: absolute; inset: 50% auto auto 50%; width: 5px; height: 5px;
  border-radius: 50%; background: currentColor; transform: translate(-50%, -50%); }
#pin-toggle[aria-pressed=true]::after { content: ""; position: absolute; inset: 50% auto auto 50%;
  width: 21px; height: 1.5px; background: currentColor; box-shadow: 0 0 0 1px var(--panel);
  transform: translate(-50%, -50%) rotate(-45deg); }
.remember { display: flex; align-items: center; gap: 10px; min-height: 44px;
  margin: 5px 0 12px; color: var(--muted); font-size: .9375rem; cursor: pointer; }
.remember input { width: 17px; height: 17px; margin: 0; accent-color: var(--accent); }
.actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
button { min-height: 46px; padding: 9px 14px; font: inherit; font-weight: 650; border-radius: 10px;
  cursor: pointer; border: 1px solid transparent; background: var(--accent); color: var(--on-accent); }
.actions button { min-width: 0; padding-inline: 10px; line-height: 1.25; }
button:hover { background: var(--accent-hover); }
button.secondary { color: var(--text); background: var(--surface); border-color: var(--field-line); }
button.secondary:hover { background: var(--panel); }
button:disabled { opacity: .65; cursor: wait; }
:is(button, input):focus-visible { outline: 3px solid var(--accent); outline-offset: 3px; }
.status-panel { background: var(--panel); border-inline-start: 1px solid var(--line); }
.status-panel h2 { margin-bottom: 14px; }
.placeholder, .message, .progress { color: var(--muted); }
.state { display: inline-flex; align-items: center; gap: 8px; padding: 4px 11px; border-radius: 20px;
  background: var(--tile); color: var(--muted); border: 1px solid var(--line); font-weight: 700; }
.state::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
.state.running { color: var(--ok); background: var(--ok-bg); border-color: transparent; }
.state.pending, .state.stopping { color: var(--warn); background: var(--warn-bg); border-color: transparent; }
.state.error { color: var(--bad); background: var(--bad-bg); border-color: transparent; }
.message { margin-top: 10px; overflow-wrap: anywhere; }
.facts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 14px 0 0; }
.facts > div, .connection { padding: 12px; min-width: 0; border: 1px solid var(--line);
  border-radius: 11px; background: var(--tile); }
dt, .connection-label { font-size: .8125rem; font-weight: 650; color: var(--muted); }
.facts dt { display: flex; align-items: center; min-height: 36px; }
dd { margin: 3px 0 0; font-weight: 650; font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
#uptime { font-size: 1.125rem; line-height: 1.3; }
#auto-stop { font-size: .9375rem; }
.fact-note { display: block; margin-top: 3px; color: var(--muted); font-size: .8125rem; font-weight: 400;
  text-wrap: balance; }
.auto-stop-label { justify-content: space-between; gap: 8px; }
button.reset { width: 36px; min-height: 36px; flex: 0 0 auto; padding: 0; font-size: 1.15rem; line-height: 1; }
.connection { margin-top: 12px; }
.connection-header { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.connection button { min-height: 36px; padding: 3px 10px; font-size: .8125rem; white-space: nowrap; }
.status-controls { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px; }
.status-controls .state { max-width: 100%; overflow-wrap: anywhere; }
.status-ip { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; margin-top: 8px; }
.status-ip-label { color: var(--muted); font-size: .75rem; font-weight: 650; }
.status-ip code { padding: 2px 8px; border: 1px solid var(--line); border-radius: 6px;
  background: var(--tile); color: var(--text); font: 600 .8125rem/1.45 ui-monospace, Consolas, monospace;
  overflow-wrap: anywhere; min-width: 0; max-width: 100%; user-select: all; }
button.stop { min-height: 36px; padding: 4px 10px; font-size: .875rem; color: var(--bad);
  background: var(--tile); border-color: currentColor; }
button.stop:hover { background: var(--bad-bg); }
.connection code { display: block; margin-top: 6px; overflow-wrap: anywhere; font-size: .875rem; }
.progress { margin-top: 12px; font-size: .875rem; }
summary { cursor: pointer; }
ol { margin: 6px 0 0; padding-left: 23px; }
@media (max-width: 640px) {
  .workspace { grid-template-columns: minmax(0, 1fr); }
  .status-panel { border-inline-start: 0; border-top: 1px solid var(--line); }
}
@media (max-width: 360px) {
  .facts { grid-template-columns: minmax(0, 1fr); }
  .status-controls .state, button.stop { padding-inline: 8px; }
}
</style>
</head>
<body>
<main>
<div class="shell">
<header class="hero">
<h1>Wake EC2</h1>
<p>Start your instance or check whether it’s running.</p>
</header>
<div class="workspace">
<form id="form">
<label class="field-label" for="pin">Access PIN</label>
<div class="pin-field">
<input id="pin" type="password" autocomplete="current-password" autocapitalize="off" spellcheck="false" required>
<button id="pin-toggle" type="button" aria-label="Show PIN" aria-controls="pin" aria-pressed="false"><span class="pin-eye" aria-hidden="true"></span></button>
</div>
<label class="remember"><input id="remember" type="checkbox"> Remember PIN on this device</label>
<div class="actions">
<button id="wake" type="submit">Wake</button>
<button id="status" type="button" class="secondary">Check status</button>
</div>
</form>
<section class="status-panel" aria-labelledby="status-heading">
<h2 id="status-heading">Instance status</h2>
<p id="placeholder" class="placeholder">Enter your PIN and select Check status to see instance details.</p>
<div>
<div class="status-controls">
<div role="status"><p id="state" class="state" hidden></p></div>
<button id="stop" type="button" class="stop" hidden>Stop instance</button>
</div>
<p id="ip-row" class="status-ip" hidden><span class="status-ip-label">IP address</span><code id="ip"></code></p>
<p id="detail" class="message" aria-live="polite" hidden></p>
<dl id="facts" class="facts" hidden>
<div id="uptime-row" hidden><dt>Uptime</dt><dd id="uptime"></dd></div>
<div id="auto-stop-row" hidden><dt class="auto-stop-label">Auto-stop
<button id="reset" class="secondary reset" type="button" aria-label="Reset idle timer" title="Reset idle timer" hidden>↻</button>
</dt><dd aria-live="polite">
<span id="auto-stop"></span><small id="auto-stop-checked" class="fact-note" hidden></small></dd></div>
</dl>
<div id="connection" class="connection" hidden>
<div class="connection-header">
<p class="connection-label">SSH command</p>
<button id="copy" type="button" class="secondary" aria-label="Copy SSH command" hidden>Copy</button>
</div>
<code id="ssh"></code>
</div>
<details id="progress" class="progress" hidden>
<summary>Wake progress</summary>
<ol id="log"></ol>
</details>
</div>
</section>
</div>
</div>
</main>
<script>
const $ = (id) => document.getElementById(id);
const states = {
  pending: "Starting", running: "Running", stopping: "Stopping", stopped: "Stopped",
  "shutting-down": "Shutting down", terminated: "Terminated", checking: "Checking status",
  requesting: "Sending wake request", stoppingRequest: "Sending stop request", error: "Request failed",
};
let timer = null, began = 0, lastState = "";
const stoppedConfirmChecks = 4;
try { const saved = localStorage.getItem("wakePin"); if (saved) { $("pin").value = saved; $("remember").checked = true; } } catch (e) {}

function note(text) {
  const item = document.createElement("li");
  item.textContent = Math.round((Date.now() - began) / 1000) + "s " + text;
  $("log").appendChild(item);
}

function formatUptime(seconds) {
  return [[86400, "d"], [3600, "h"], [60, "m"], [1, "s"]].flatMap(([unit, suffix]) => {
    const part = Math.floor(seconds / unit);
    seconds %= unit;
    return part ? [part + suffix] : [];
  }).join(" ") || "0s";
}

function autoStopLabel(status) {
  const labels = {
    held: "On hold · Activity detected", waiting: "Waiting for the first idle check",
    paused: "Paused", "dry-run": "Dry run", checking: "Waiting for the next check",
    stopping: "Stop requested", reset: "Reset requested",
  };
  const seconds = status.remainingSeconds;
  if (status.state !== "idle" || !Number.isInteger(seconds)) return labels[status.state] || "Unavailable";
  if (seconds === 0) return "Stop check due";
  if (seconds < 60) return "Less than 1 min left";
  const minutes = Math.ceil(seconds / 60);
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor(minutes / 60) % 24;
  const remainder = minutes % 60;
  const parts = days ? [days + (days === 1 ? " day" : " days"), hours && hours + " hr"]
    : [hours && hours + " hr", remainder && remainder + " min"];
  return "About " + parts.filter(Boolean).join(" ") + " left";
}

function show(data, failed = false, waking = false) {
  const state = failed ? "error" : data.state;
  $("placeholder").hidden = true;
  $("state").hidden = false;
  $("state").textContent = states[state] || "Unknown state";
  $("state").className = "state " + state;
  $("stop").hidden = state !== "running";
  $("detail").textContent = failed ? (data.error || "Try again.") : (data.message || "");
  $("detail").hidden = !$("detail").textContent;

  const ip = !failed && (data.publicIp || data.privateIp);
  const hasUptime = state === "running" && data.uptimeSeconds !== undefined;
  const autoStop = state === "running" && data.autoStop;
  $("facts").hidden = !hasUptime && !autoStop;
  $("ip-row").hidden = !ip;
  $("ip").textContent = ip || "";
  $("uptime-row").hidden = !hasUptime;
  $("uptime").textContent = Number.isInteger(data.uptimeSeconds)
    ? formatUptime(data.uptimeSeconds) : "Unavailable";
  $("auto-stop-row").hidden = !autoStop;
  $("reset").hidden = !autoStop || ["paused", "dry-run", "unavailable", "stopping", "reset"].includes(autoStop.state);
  $("auto-stop").textContent = autoStop ? autoStopLabel(autoStop) : "";
  const age = autoStop ? autoStop.checkedAgoSeconds : null;
  const checked = $("auto-stop-checked");
  checked.hidden = !Number.isInteger(age);
  checked.textContent = checked.hidden ? "" : "Last checked " + new Date(Date.now() - age * 1000)
    .toLocaleTimeString(undefined, {hour: "numeric", minute: "2-digit"});

  const ssh = !failed && data.ready && data.ssh;
  $("connection").hidden = !ssh;
  $("ssh").textContent = ssh || "";
  $("copy").textContent = "Copy";
  if (waking && !failed && state !== lastState) {
    note(states[state] || "Unknown state");
    lastState = state;
    $("progress").hidden = false;
  }
}

async function call(action, waking) {
  const pin = $("pin").value.trim();
  try {
    if ($("remember").checked) localStorage.setItem("wakePin", pin); else localStorage.removeItem("wakePin");
  } catch (e) {}
  const response = await fetch(location.pathname, {
    method: "POST", headers: { "content-type": "application/json", "accept": "application/json" },
    body: JSON.stringify({ action, pin, wait: 0, uptime: !waking, ...(action === "stop" ? { confirm: true } : {}) }),
  });
  let data = {};
  try { data = await response.json(); } catch (e) { data = { error: "Unexpected response" }; }
  // Transitions and rejected resets can include a usable instance status.
  const failed = (!response.ok && response.status !== 409 && action !== "reset") || typeof data.state !== "string";
  show(data, failed, waking);
  return failed ? null : data;
}

async function run(action, attempt = 0, waking = action === "wake", stoppedChecks = 0) {
  clearTimeout(timer);
  if (!$("pin").value.trim()) {
    $("pin").value = "";
    $("pin").reportValidity();
    return;
  }
  if (attempt === 0) {
    began = Date.now();
    lastState = "";
    $("log").textContent = "";
    $("progress").hidden = true;
    $("progress").open = false;
    const startingState = { status: "checking", wake: "requesting", stop: "stoppingRequest", reset: "checking" };
    show({ state: startingState[action] });
  }
  $("wake").disabled = $("status").disabled = $("reset").disabled = true;
  try {
    const data = await call(action, waking);
    if (!data || !waking) return;
    const next = data.startAccepted === true ? "status" : action;
    stoppedChecks = next === "status" && data.state === "stopped" ? stoppedChecks + 1 : 0;
    if (next === "status" && (data.state === "stopping" || stoppedChecks >= stoppedConfirmChecks)) {
      $("detail").textContent = data.message || "Wake ended before the instance was ready.";
      $("detail").hidden = false;
    } else if (data.ready) {
      note("Ready");
    } else if (attempt < 60 && !["terminated", "shutting-down"].includes(data.state)) {
      if (stoppedChecks) {
        $("detail").textContent = "Checking whether the instance is starting.";
        $("detail").hidden = false;
      }
      timer = setTimeout(() => run(next, attempt + 1, true, stoppedChecks), 5000);
    }
  } catch (e) {
    show({ error: "Network error. Try again." }, true);
  } finally {
    $("wake").disabled = $("status").disabled = $("reset").disabled = false;
  }
}

$("form").addEventListener("submit", (event) => { event.preventDefault(); run("wake"); });
$("pin-toggle").addEventListener("click", (event) => {
  const showPin = $("pin").type === "password";
  $("pin").type = showPin ? "text" : "password";
  event.currentTarget.setAttribute("aria-pressed", String(showPin));
});
$("status").addEventListener("click", () => run("status"));
$("reset").addEventListener("click", () => {
  if (window.confirm("Reset the idle timer? This gives the instance a fresh idle window.")) return run("reset");
});
$("stop").addEventListener("click", () => {
  if (window.confirm("Stop this instance now? This will disconnect users and interrupt running work.")) run("stop");
});
if (navigator.clipboard) {
  $("copy").hidden = false;
  $("copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("ssh").textContent);
      $("copy").textContent = "Copied";
    } catch (e) {
      $("copy").textContent = "Copy manually";
      const range = document.createRange();
      range.selectNodeContents($("ssh"));
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
  });
}

// One-tap bookmark: https://.../#YOUR_PIN wakes at once. The part after # is never sent to AWS.
if (location.hash.length > 1) {
  let pin = "";
  try { pin = decodeURIComponent(location.hash.slice(1)); } catch (e) {}
  history.replaceState(null, "", location.pathname + location.search);
  if (pin) { $("pin").value = pin; $("remember").checked = true; run("wake"); }
}
</script>
</body>
</html>
"""


# Requests and replies -----------------------------------------------------

def lowered(headers):
    return {name.lower(): value for name, value in (headers or {}).items()}


def read_request(event):
    """Return a dict of request fields from a JSON or form body."""
    body = event.get("body") or ""
    if event.get("isBase64Encoded"):
        # Function URLs hand over form bodies (curl -d) base64-encoded.
        body = base64.b64decode(body).decode("utf-8")
    headers = lowered(event.get("headers"))
    kind = headers.get("content-type", "")
    if "json" in kind or body.lstrip().startswith("{"):
        fields = json.loads(body) if body.strip() else {}
        if not isinstance(fields, dict):
            raise ValueError("JSON object expected")
        fields["_body"] = "json"
    else:
        form = urllib.parse.parse_qs(body, keep_blank_values=True)
        fields = {name: values[-1] for name, values in form.items() if values[-1]}
        for name in ("confirm", "uptime"):
            values = form.get(name, [])
            if values in (["true"], ["false"]):
                fields[name] = values[0] == "true"
        fields["_body"] = "form"
    fields["pin"] = str(fields.get("pin") or "").strip()[:128]
    return fields, headers


def wants_text(fields, headers):
    chosen = str(fields.get("format", "")).lower()
    if chosen in {"text", "json"}:
        return chosen == "text"
    accept = headers.get("accept", "")
    if "application/json" in accept:
        return False
    if "text/plain" in accept:
        return True
    return fields.get("_body") == "form"


def as_text(data):
    if "error" in data:
        return f"error: {data['error']}\n"
    lines = [f"state: {data['state']}", f"ready: {'yes' if data.get('ready') else 'no'}"]
    if "startAccepted" in data:
        lines.append(f"start_accepted: {'yes' if data['startAccepted'] else 'no'}")
    if "uptimeSeconds" in data:
        uptime = data["uptimeSeconds"]
        lines.append(f"uptime_seconds: {uptime if uptime is not None else 'unavailable'}")
    if "autoStop" in data:
        auto_stop = data["autoStop"]
        lines.append(f"auto_stop: {auto_stop['state']}")
        if "remainingSeconds" in auto_stop:
            lines.append(f"auto_stop_remaining_seconds: {auto_stop['remainingSeconds']}")
        if "checkedAgoSeconds" in auto_stop:
            lines.append(f"auto_stop_checked_ago_seconds: {auto_stop['checkedAgoSeconds']}")
    for label, name in (("message", "message"), ("public_ip", "publicIp"),
                        ("private_ip", "privateIp"), ("ssh", "ssh")):
        if data.get(name):
            lines.append(f"{label}: {data[name]}")
    if data.get("progress"):
        lines.append("progress:")
        lines += [f"  {step['seconds']:>3}s  {step['event']}" for step in data["progress"]]
    return "\n".join(lines) + "\n"


def reply(status, data, text=False, extra=None):
    kind = "text/plain; charset=utf-8" if text else "application/json"
    return {"statusCode": status, "body": as_text(data) if text else json.dumps(data),
            "headers": {**HEADERS, **(extra or {}), "content-type": kind}}


def plural(count, word):
    if count == 1:
        return f"{count} {word}"
    return f"{count} {word[:-1]}ies" if word.endswith("y") else f"{count} {word}s"


def page():
    csp = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
           "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
    return {"statusCode": 200, "body": PAGE, "headers": {
        **HEADERS, "content-type": "text/html; charset=utf-8", "content-security-policy": csp}}


def help_text():
    return {"statusCode": 200, "body": HELP,
            "headers": {**HEADERS, "content-type": "text/plain; charset=utf-8"}}


def pin_matches(pin):
    expected = os.environ.get("WAKE_PIN", "")
    if not expected or not pin:
        return False
    return hmac.compare_digest(str(pin).encode("utf-8"), expected.encode("utf-8"))


# Lockout: limit repeated PIN guesses ---------------------------------------

LOCK_KEY = {"id": {"S": "wake"}}


def lock_settings():
    tries = int(os.environ.get("MAX_WRONG_TRIES", "5"))
    seconds = int(os.environ.get("LOCK_MINUTES", "15")) * 60
    return tries, seconds


def check_lock():
    table = os.environ.get("LOCK_TABLE")
    if not table:
        return {}
    return ddb.get_item(TableName=table, Key=LOCK_KEY, ConsistentRead=True).get("Item", {})


def lock_number(item, key):
    return int(item.get(key, {}).get("N", "0"))


def retry_after(item, now):
    return max(0, lock_number(item, "until") - now)


def revision_check(item):
    names = {"#v": "revision"}
    values = {}
    condition = "attribute_not_exists(#v)"
    if "revision" in item:
        condition = "#v = :previous"
        values[":previous"] = item["revision"]
    return condition, names, values


def record_failure(item):
    table = os.environ.get("LOCK_TABLE")
    if not table:
        return 0, 0
    tries, seconds = lock_settings()
    for _ in range(12):
        now = int(time.time())
        locked = retry_after(item, now)
        if locked:
            return locked, 0
        since = lock_number(item, "since")
        fails = lock_number(item, "fails") if now - since < seconds else 0
        until = now + seconds if fails + 1 >= tries else 0
        condition, names, values = revision_check(item)
        fields = {"fails": fails + 1, "since": since if fails else now,
                  "until": until, "expires": (until or now) + 86400}
        updated = {**LOCK_KEY, **{key: {"N": str(value)} for key, value in fields.items()},
                   "revision": {"S": uuid.uuid4().hex}}
        options = {"ExpressionAttributeValues": values} if values else {}
        try:
            ddb.put_item(TableName=table, Item=updated, ConditionExpression=condition,
                         ExpressionAttributeNames=names, **options)
            return retry_after(updated, now), tries - fails - 1
        except ClientError as error:
            if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise
            item = check_lock()
    raise RuntimeError("PIN counter update contention")


def clear_failures(item):
    condition, names, values = revision_check(item)
    options = {"ExpressionAttributeValues": values} if values else {}
    try:
        ddb.delete_item(TableName=os.environ["LOCK_TABLE"], Key=LOCK_KEY,
                        ConditionExpression=condition, ExpressionAttributeNames=names, **options)
        return True
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        return False


def locked_reply(seconds, text):
    minutes = max(1, -(-seconds // 60))
    return reply(429, {"error": f"Too many wrong PIN tries. Try again in {plural(minutes, 'minute')}.",
                       "retryAfterSeconds": seconds}, text, {"retry-after": str(seconds)})


def wait_seconds(fields, text, action, context):
    raw = fields.get("wait")
    if raw in (None, ""):
        seconds = TEXT_WAKE_WAIT if text and action == "wake" else 0
    elif str(raw).lower() in {"yes", "true"}:
        seconds = MAX_WAIT_SECONDS
    else:
        seconds = int(float(raw))
    seconds = max(0, min(seconds, MAX_WAIT_SECONDS))
    if context is not None:
        seconds = min(seconds, max(0, context.get_remaining_time_in_millis() // 1000 - 10))
    return seconds


# EC2 --------------------------------------------------------------------

def describe(instance_id):
    return ec2.describe_instances(InstanceIds=[instance_id])["Reservations"][0]["Instances"][0]


def parse_guest_status(output):
    uptime, *details = output.splitlines()
    uptime = float(uptime.split()[0])
    if not math.isfinite(uptime) or uptime < 0:
        raise ValueError("Invalid guest uptime")
    result = {"uptimeSeconds": int(uptime), "autoStop": {"state": "unavailable"}}
    if not details:
        return result  # An older version of the SSM document sends only uptime.
    mode = details[0]
    if mode in {"paused", "dry-run", "reset"}:
        result["autoStop"]["state"] = mode
    elif mode == "active":
        if len(details) == 1:
            # The timer first checks about five minutes after boot.
            if uptime < 420:
                result["autoStop"]["state"] = "waiting"
            return result
        try:
            sample = json.loads(details[1])
            age = uptime - sample["checked"]
            state = sample["state"]
            if not -1 <= age <= GUEST_STATUS_MAX_AGE:
                return result
            if state not in {"idle", "held", "checking", "stopping", "unavailable", "reset"}:
                return result
            status = {"state": state, "checkedAgoSeconds": max(0, int(age))}
            if state == "idle":
                status["remainingSeconds"] = max(0, math.ceil(sample["deadline"] - uptime))
        except (KeyError, TypeError, ValueError, OverflowError):
            return result
        result["autoStop"] = status
    return result


def guest_status(instance_id, *, reset=False):
    """Use the fixed SSM document to read guest status or request a timer reset."""
    unavailable = {"uptimeSeconds": None, "autoStop": {"state": "unavailable"}}
    document = os.environ.get("UPTIME_DOCUMENT")
    if not document:
        return unavailable
    deadline = time.monotonic() + UPTIME_WAIT_SECONDS
    try:
        options = {"Parameters": {"Operation": ["reset"]}} if reset else {}
        response = ssm.send_command(InstanceIds=[instance_id], DocumentName=document,
                                    TimeoutSeconds=30, **options)
        command_id = response["Command"]["CommandId"]
        while time.monotonic() < deadline:
            try:
                result = ssm.get_command_invocation(CommandId=command_id, InstanceId=instance_id)
            except ClientError as error:
                if error.response["Error"]["Code"] != "InvocationDoesNotExist":
                    raise
            else:
                status = result["Status"]
                if status == "Success":
                    return parse_guest_status(result["StandardOutputContent"])
                if status not in {"Pending", "InProgress", "Delayed"}:
                    print(f"Uptime command ended with status {status}")
                    return unavailable
            time.sleep(0.5)
    except (BotoCoreError, ClientError, KeyError, IndexError, ValueError, OverflowError) as error:
        reason = error.response["Error"]["Code"] if isinstance(error, ClientError) else type(error).__name__
        print(f"Uptime unavailable ({reason})")
        return unavailable
    print("Uptime command did not respond in time")
    return unavailable


def summary(instance, state):
    public, private = instance.get("PublicIpAddress"), instance.get("PrivateIpAddress")
    address = public or private
    ready = state == "running" and bool(address)
    data = {"state": state, "ready": ready, "publicIp": public, "privateIp": private,
            "sshUser": os.environ["SSH_USER"]}
    if ready:
        data["ssh"] = f"ssh {data['sshUser']}@{address}"
    return data


def wake(instance_id, budget):
    """Start the instance if needed and wait up to budget seconds until it is ready."""
    began = time.monotonic()
    progress, last, accepted = [], None, False
    stopped_checks = 0

    def note(event):
        progress.append({"seconds": int(time.monotonic() - began), "event": event})

    while True:
        instance = describe(instance_id)
        state = instance["State"]["Name"]
        if state != last:
            note(state)
            last = state
        if state == "stopped" and not accepted:
            try:
                result = ec2.start_instances(InstanceIds=[instance_id])
                accepted = True
                state = last = result["StartingInstances"][0]["CurrentState"]["Name"]
                note(f"start requested, now {state}")
            except ClientError as error:
                if error.response["Error"]["Code"] != "IncorrectInstanceState":
                    raise
                note("state changed during start, retrying")
        accepted = accepted or state in {"pending", "running"}
        stopped_checks = stopped_checks + 1 if accepted and state == "stopped" else 0
        data = summary(instance, state)
        start_failed = accepted and (state == "stopping" or stopped_checks >= STOPPED_CONFIRM_CHECKS)
        if data["ready"] or state in ENDED or start_failed:
            break
        if time.monotonic() - began + POLL_SECONDS > budget:
            break
        time.sleep(POLL_SECONDS)
    if data["ready"]:
        note("ready")
    elif start_failed:
        data["message"] = "The instance did not stay up. Check its status before trying Wake again."
    elif accepted and state == "stopped":
        data["message"] = "AWS accepted the start. Check status again to confirm the instance state."
    elif state == "stopping":
        data["message"] = "The instance is still stopping. Retry Wake after it stops."
    elif state not in ENDED:
        data["message"] = "Starting. This usually takes under a minute."
    return {**data, "startAccepted": accepted, "progress": progress}, start_failed


def stop(instance_id, text):
    state = describe(instance_id)["State"]["Name"]
    if state == "running":
        try:
            result = ec2.stop_instances(InstanceIds=[instance_id])
            state = result["StoppingInstances"][0]["CurrentState"]["Name"]
        except ClientError as error:
            code = error.response["Error"]["Code"]
            if code == "IncorrectInstanceState":
                state = describe(instance_id)["State"]["Name"]
            else:
                print(f"Stop request failed ({code})")
                return reply(502, {"error": "AWS rejected the stop request. Check the instance in the EC2 console."}, text)
    if state == "stopping":
        status, message = 202, "The instance is stopping. Check status to see when it has stopped."
    elif state == "stopped":
        status, message = 200, "The instance is stopped."
    else:
        status, message = 409, "The instance can only be stopped while it is running. Check status and try again."
    return reply(status, {"state": state, "ready": False, "message": message}, text)


def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method")
    headers = lowered(event.get("headers"))
    if method == "GET":
        accept = headers.get("accept", "")
        if "text/html" in accept:
            return page()
        return reply(200, API) if "application/json" in accept else help_text()
    if method != "POST":
        return reply(405, {"error": "Use GET for the page or POST for the API"})
    try:
        fields, headers = read_request(event)
    except (ValueError, UnicodeDecodeError):
        return reply(400, {"error": "Send a JSON or form body"})
    text = wants_text(fields, headers)
    try:
        item = check_lock()
        locked = retry_after(item, int(time.time()))
        if locked:
            return locked_reply(locked, text)
        if not pin_matches(fields["pin"]):
            locked, remaining = record_failure(item)
            if locked:
                return locked_reply(locked, text)
            message = "Wrong PIN"
            if os.environ.get("LOCK_TABLE"):
                message += f". {plural(remaining, 'try')} left before a {lock_settings()[1] // 60}-minute lock."
            return reply(403, {"error": message}, text)
        if item and not clear_failures(item):
            locked = retry_after(check_lock(), int(time.time()))
            if locked:
                return locked_reply(locked, text)
    except Exception as error:
        print(f"PIN counter unavailable ({type(error).__name__})")
        return reply(503, {"error": "Temporarily unavailable. Start the instance from the EC2 console."}, text)
    action = str(fields.get("action", "status")).lower()
    if action not in API["actions"]:
        return reply(400, {"error": "action must be status, wake, stop or reset"}, text)
    try:
        return ec2_action(action, fields, text, context)
    except (ClientError, BotoCoreError, LookupError) as error:
        code = error.response.get("Error", {}).get("Code") if isinstance(error, ClientError) else type(error).__name__
        print(f"EC2 {action} failed ({code})")
        return reply(502, {"error": "Could not complete the EC2 request. Check the instance in the EC2 console."}, text)


def ec2_action(action, fields, text, context):
    instance_id = os.environ["INSTANCE_ID"]
    if action == "stop":
        if fields.get("confirm") is not True:
            return reply(400, {"error": "Confirm the stop with confirm=true in a form or confirm: true in JSON."}, text)
        return stop(instance_id, text)
    if action in {"status", "reset"}:
        instance = describe(instance_id)
        data = summary(instance, instance["State"]["Name"])
        if action == "reset":
            if data["state"] != "running":
                return reply(409, {**data, "message": "The instance must be running to reset the timer."}, text)
            data.update(guest_status(instance_id, reset=True))
            mode = data["autoStop"]["state"]
            if mode == "reset":
                data["message"] = "Reset requested. Check status after the next idle check."
                return reply(202, data, text)
            if mode in {"paused", "dry-run"}:
                data["message"] = "The timer must be live to reset it."
                return reply(409, data, text)
            data["message"] = "Could not confirm the reset. Check status and try again."
            return reply(503, data, text)
        if data["state"] == "running" and fields.get("uptime") is not False:
            data.update(guest_status(instance_id))
        print(f"status: {data['state']}")
        return reply(200, data, text)

    try:
        budget = wait_seconds(fields, text, action, context)
    except (TypeError, ValueError, OverflowError):
        return reply(400, {"error": "wait must be a number of seconds"}, text)
    data, start_failed = wake(instance_id, budget)
    print(f"wake: {data['state']} ready={data['ready']} after {data['progress'][-1]['seconds']}s")
    if data["ready"]:
        status = 200
    elif data["state"] in ENDED or data["state"] == "stopping" or start_failed:
        status = 409
    else:
        status = 202
    return reply(status, data, text)
