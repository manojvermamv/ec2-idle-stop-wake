# 🧪 Testing

[README](README.md) · [How it works](WORKFLOW.md) · [Setup](SETUP.md) · [Agent setup](AGENT_SETUP.md) · [Runbook](RUNBOOK.md)

> [!TIP]
> **In short**
> - **Most people need one test:** the 5-minute [live test](#-level-5-live-acceptance-cycle) after setup. The instance stops, you wake it, and your files are still there.
> - **The other levels** are for checking before going live, or after changing the code.

---

## 🪜 Test levels

Each level proves a bit more. The first four never stop your instance.

| Level | Proves | Where | Safe? |
|---|---|---|---|
| 🔵 1. Unit tests | The program logic works. | Any computer | Yes |
| 🔵 2. Template check | The AWS stack file is valid. | Any computer | Yes |
| 🔵 3. Account check | Your account and instance are suitable. | CloudShell | Yes, read-only |
| 🟡 4. Instance check | Connections, permissions and email work on the instance. | Instance | Sends one test email |
| 🟢 5. Live test | Everything, for real. | Everywhere | **Stops the instance** |

---

## 🔵 Level 1: Unit tests

**▶ Run in:** any computer with Python 3.6 or newer. No AWS access is needed.

```bash
python -B -m unittest discover -s src -v
```

**You should see:** `OK` at the end.

<details>
<summary>What the tests cover</summary>

| Group | Covers |
|---|---|
| `IdleTests` | Warns once and stops once, activity resets the clock, gaps, last-moment check, email failures, stop retry, settings checks |
| `HealthTests` | The monthly "still working" email: sends once a month, month rollover, off switch, no topic, a failed send retried at most once a day, damaged files, stop counting, settings checks |
| `ActivityTests` | Counting logged-in sessions, Session Manager, long-job check results |
| `WatchTests` | The ready-made long-job check (`--watch`) against fake process lists: each group, jobs that never finish, zombies, the age limit, idle agents, the timer not counting itself, settings checks, the installer's group check |
| `SigningTests` | AWS request signing, against AWS's published example (and against the official AWS library, botocore, when it's installed) |
| `CheckTests` | `--check` passes and fails correctly |
| `WakeClientTests` | The optional SSH helper: fast path, wake and wait, fall back to the wake page, `--no-wake`, timeouts, wrong PIN or lock, command line, data relay |
| `LambdaTests` | Browser and JSON discovery routes, PIN lockout, status and Linux uptime, wake and progress, confirmed manual stops, and AWS error handling |
| `TemplateTests` | The stack embeds the current Lambda code, fits the inline template limit, keeps the expected settings, and uses placeholders in lockout recovery examples |
| `SpendAlertDocsTests` | The spend alert stays in the docs, which use placeholders and reserved example IP addresses |
| `DocsTests` | The docs still match the code: options, settings, outputs, links. The same as `python src/check_docs.py` |

</details>

## 🔵 Level 2: Template check

**▶ Run in:** any computer

```bash
pip install cfn-lint && cfn-lint src/ec2-idle-stack.yaml
```

**You should see:** no output.

## 🔵 Level 3: Account check

**▶ Run in:** CloudShell · 🔒 **Changes nothing**

```bash
cd ec2-idle-stop-wake/src && bash discover.sh --instance <INSTANCE_ID>
```

**You should see:** no `UNSUPPORTED` or `FIX` lines under **Findings**.

## 🟡 Level 4: Instance check

The installer already runs this. To run it again, **▶ run in:** the instance

```bash
sudo bash -c 'set -a; . /etc/ec2-idle.conf; exec python3 /usr/local/sbin/ec2_idle.py --check --test-email'
```

**You should see:** every line starting with `OK`, then `All checks passed.`, and a test email arrives. Connected over SSH and want the check to confirm your login is seen? Add `--expect-session` (it fails in a Session Manager shell, which is counted separately).

## Dry-run on the instance

Check the installed service command. If it already includes `--dry-run`, let the timer run on its usual schedule. Disconnect SSH so the countdown can advance, then read the recent log after reconnecting. Look for `DRY RUN` and the actions the timer would have requested.

```bash
systemctl show -p ExecStart ec2-idle.service
sudo journalctl -u ec2-idle.service -b -n 30 --no-pager
```

On a standard live install, pause the live timer before testing on a host that must stay running. A one-off check can read the installed settings and use a fresh state folder. If `ExecStart` shows a different Python path, use that path below.

```bash
sudo systemctl stop ec2-idle.timer ec2-idle.service &&
  sudo systemctl disable ec2-idle.timer &&
  sudo bash -c 'set -a; . /etc/ec2-idle.conf; dir=$(mktemp -d /run/ec2-idle-check.XXXXXX) && exec /usr/bin/python3 -I -S /usr/local/sbin/ec2_idle.py --dry-run "$dir"'
```

The one-off check uses the real activity checks and logs what it would do without calling AWS to stop or send email. An existing custom workload probe can still run. Expect an active SSH connection to show as busy. Use a scheduled dry-run service and disconnect to see the idle countdown advance. The one-off check does not re-enable the live timer.

A signed-in SSH connection keeps resetting the clock. To check both sides, leave a quiet SSH command running through one tick, then disconnect and verify the idle countdown in the log. Use the regression tests for short jobs and logins at the shutdown deadline and for AWS wake and stop replies.

## 🟢 Level 5: Live acceptance cycle

> [!WARNING]
> This **really stops your instance**. Save your work first. If waking fails, use the [other ways to wake](RUNBOOK.md#-if-waking-doesnt-work).

| Step | Do this | Where | You should see |
|---|---|---|---|
| 1 | `bash install_guest.sh --warn 2 --stop 4`, **on the instance** (not your PC). The topic and wake link are kept from the first install. | Instance | `Installed. Warning at 2 idle minutes, stop at 4.` |
| 2 | Close **every** connection and editor window | Your devices | – |
| 3 | Wait about 3 minutes | – | One warning email arrives |
| 4 | Wait about 2 more minutes | EC2 console | **Stopped** |
| 5 | `curl -d pin=<PIN> -d action=wake <WAKE_URL>` | Any terminal | `ready: yes` and an `ssh:` line |
| 6 | Connect and look at your files | Instance | Everything is still there |
| 7 | `bash install_guest.sh --warn 30 --stop 45` | Instance | Back to 30 and 45 minutes, with no extra test email. (A plain reinstall keeps the last times, so say them.) |

**Emails to expect in a first test:** **three**: the setup test email (first install only), one warning, and one "stopped" email with your wake link. If you turned on the optional backup alarm, a fourth "ALARM" email can arrive about 20 minutes after the stack is created on an already-idle instance.

<details>
<summary>Cleaner way: short timings that disappear at the next boot (no step 7)</summary>

Instead of step 1, keep the normal 30/45 install and add a temporary override that lives only in memory. The next boot, which is the wake in step 5, goes back to 30/45 by itself.

**▶ Run in:** the instance

```bash
printf 'WARN_MINUTES=2\nSTOP_MINUTES=4\n' | sudo tee /run/ec2-idle-test.env >/dev/null
sudo mkdir -p /run/systemd/system/ec2-idle.service.d
printf '[Service]\nEnvironmentFile=/run/ec2-idle-test.env\n' | sudo tee /run/systemd/system/ec2-idle.service.d/test.conf >/dev/null
sudo systemctl daemon-reload
```

**You should see:** `systemctl show ec2-idle.service -p EnvironmentFiles` lists `/etc/ec2-idle.conf` first, then `/run/ec2-idle-test.env`. Then continue from step 2.

</details>

**Optional extra checks**
- [ ] **Schedule:** set the start time a few minutes ahead in the intended time zone. Start from **Stopped** and watch for the scheduled start without using the wake page.
- [ ] **Readiness:** after wake, check EC2 state and IP, then verify an SSH or Session Manager connection from the network you use. Check any required application separately.
- [ ] **Long-job check:** start your real job, disconnect, and wait past the stop time. The instance should keep running, and the log should say `Busy (workload)` for your own check, or `Busy (watched job: ...)` for the ready-made one (`--watch`).
- [ ] **Ready-made check:** run the installer with `--watch builds`, start a real build in the background (or a large `pip install`), and run the `--check` command from the [Runbook](RUNBOOK.md#-fix-a-problem). It should list the job under "running now". When you're done, run the installer with `--watch off` if you don't want the check.
- [ ] **Monthly note:** on the instance, run `sudo sh -c 'echo "{\"month\": \"2020-01\"}" > /var/lib/ec2-idle/health.json'` (any past month works). Within a minute you should get the "idle stop is still working" email, and `cat /var/lib/ec2-idle/health.json` shows the current month. It doesn't send a second one that month.
- [ ] **Lockout drill:** type a wrong PIN 5 times on the wake page. It should say "Too many wrong PIN tries". Run **ClearLockCommand** from the stack's outputs, then use the right PIN. It should work straight away. (Never use your real PIN in a chat while you do this.)
- [ ] **Phone:** wake from your phone. Check the PIN eye toggle and **Copy** for the SSH command. **Running** and **Stop instance** share a line, with the labeled IP below. The page should show wake progress as EC2 starts.
- [ ] **Uptime and JSON:** while the guest is online in Systems Manager, compare **Uptime** and the JSON `uptimeSeconds` with `/proc/uptime`. Request JSON discovery and confirm it contains action names and no instance values.
- [ ] **Auto-stop status:** with Systems Manager online, check status while an SSH session is open and again after closing it and waiting for an idle check. Look for **On hold** followed by an estimate. Check **Paused** by briefly pausing the timer, then turn it back on.
- [ ] **Reset idle timer:** select the reset button and cancel to check that the timer stays as it was. Then select the button and confirm, or send the PIN-protected `reset` action. Check status after the next timer check for a fresh idle window.
- [ ] **Manual stop:** while running, open **Stop instance** and cancel. EC2 should stay running. To test a real shutdown, use a test instance or an approved maintenance window, confirm the stop, then check for **Stopped**.

---

## 🤖 Automatic checks (CI)

Every push to `main`, and every pull request, runs these on GitHub, in [`.github/workflows/ci.yml`](.github/workflows/ci.yml). Nothing for you to do.

| Job | What it proves |
|---|---|
| **Lint, docs and systemd units** | The stack file is valid (`cfn-lint`), the shell scripts parse and pass `shellcheck`, the docs match the code (`check_docs.py`), and systemd accepts the unit files. |
| **Python 3.6 to 3.14** | The unit tests pass on the oldest and newest Python the timer supports, in the official Python images. |
| **Distro images** | On each image (Ubuntu, Debian, Amazon Linux, Rocky, Alma, Oracle Linux, CentOS Stream, Fedora, openSUSE and Arch, plus four on arm64): the installer finds or installs the prerequisites the way it would on a real instance, then the unit tests run on that distro's own Python. |

CI can't start systemd inside a container, so it can't enable the timer or stop an instance. That part is tested only on a real instance (levels 4 and 5).

## 🔁 After changing code

| You changed | Then run |
|---|---|
| `src/wake_ec2.py` | `python src/sync_template.py`, then levels 1 and 2. Update the stack, then check the affected browser or JSON action on **WakePageUrl**. |
| `src/ec2_idle.py` or the timer files | Level 1, then the installer again (level 4). Push, and check that CI is green on every distro. |
| `src/install_guest.sh` | Level 1, then CI's distro jobs, then the installer on a real instance |
| Any `.md` file | `python src/check_docs.py` |
| `src/ec2-idle-stack.yaml` | Level 2, then update the stack |
| `src/ec2_up.py` | Level 1, then connect with `ssh ec2-workspace` while the instance is stopped, and again while it's running |

Edit the raw HTML, CSS, and JavaScript in the `PAGE` block of [wake_ec2.py](src/wake_ec2.py). The sync script packages that source into the CloudFormation template, and the tests check that both copies match.

## 📋 Results so far

| Check | Result |
|---|---|
| Earlier suite of 105 unit tests on Windows, Python 3.13 (the botocore comparison is skipped when botocore isn't installed) | ✅ Passed |
| Request signing matches AWS's published example and botocore | ✅ Passed |
| Template check (`cfn-lint`) | ✅ Clean |
| `discover.sh` against simulated AWS answers (your setup, and a worst case with every blocker) | ✅ Passed |
| `temp_ssh.sh` against a simulated AWS CLI: open, already-open guard, status, expired-rule cleanup, close, input guards | ✅ Passed |
| `temp_ssh.sh` open, status and close on a live account (rule for one IP, SSH reachable, rule removed) | ✅ Passed |
| Stack update to the current template on a live account; `curl -d pin=...` wake and status; wrong-PIN message | ✅ Passed (this found and fixed a bug: form bodies arrive base64-encoded) |
| Installer on the real Ubuntu 24.04 instance with `--warn 2 --stop 4`, then a real warning email, stop and wake | ✅ Passed |
| `temp_ssh.sh` after the review fixes (refused revoke, unreadable list, closing only one port) against a simulated AWS CLI | ✅ Passed |
| `discover.sh` with every read denied: reports "UNKNOWN" and "COULD NOT CHECK" instead of "fine" | ✅ Passed (simulated AWS CLI) |
| `EnableSessionManager=yes` on a live account | ✅ The guest came online in Systems Manager and returned live uptime. Interactive shell was outside this check. |
| Original v1.0.1 build | ✅ 168 unit tests passed locally and all 33 GitHub CI jobs passed |
| Idle locks and agent servers on the real Ubuntu 24.04 instance (systemd 255) | ✅ The timer saw a real Linux idle lock and let the idle clock advance with a quiet Codex server. During the v1.0.1 live test it reset the clock when the maintenance Codex server became busy. |
| v1.0.1 redeploy and short real stop on Ubuntu 24.04 | ✅ The live page matched the release. A second run paused AI process monitoring and email for the test, while SSH and the other workload checks stayed active. The guest requested a stop after two idle minutes. AWS automation confirmed `stopped` and restarted the host. The normal 30-minute warning and 45-minute stop settings returned on boot. The PIN wake and emails were outside this run. |
| Updated wake page on phone and desktop | ✅ Checked the labeled IP and action layout at 320, 390, 412, and 1440 pixels in Chromium. Verified that the live page served the checked layout. |
| Updated auto-stop status and reset | ✅ Checked the live countdown, SSH hold, paused timer, and reset from terminal text and JSON. Browser tests confirmed that cancelling the reset sends no request. The host stayed running. |
| Manual stop and scoped permission | ✅ Confirmed stop passed with a simulated EC2 response. Live IAM simulation allowed only the configured instance, and cancelling kept it running. |
| JSON discovery, authenticated status and stop confirmation | ✅ Live discovery listed status, wake, reset, and stop. Uptime matched Linux. A missing or conflicting form confirmation returned `400`. The confirmed form and JSON stop paths passed in tests with simulated EC2 responses. |
| `ec2_up.py` end to end against a fake wake page and fake SSH server: wake, wait and connect; fast path with no wake page call; wrong PIN message | ✅ Passed |
| Services allowed on the AWS Free plan | ✅ Confirmed from AWS docs |
| Live run on a real account (Ubuntu 24.04, m7i-flex.large, Sydney), deployed by a fresh AI agent from this repository through an AWS MCP server | ✅ Passed |
| Level 4: instance check, test email delivered | ✅ Passed |
| Level 5: warning at 2 idle minutes, stop requested at about 4.3, **Stopped** about 35 s later | ✅ Passed |
| Level 5: wake through the API, `ready: yes` in 4 s, files intact | ✅ Passed |
| Fresh redeploy by a new AI agent from this repository (complete removal, new stack, new timer, real warn and stop cycle with the reboot-proof short timings, 4 emails sent and delivered, none failed, instance left stopped. The backup alarm was on by default then, which is why it was 4 and not 3) | ✅ Passed |
