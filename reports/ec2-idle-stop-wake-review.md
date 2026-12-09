# EC2 Idle Stop and Wake review

The original review covered version `0eaca73` in two rounds. The first followed the shutdown and wake paths separately. The second checked the findings against the code, tests, and guides. The host follow-up checked the installed Ubuntu 24.04 timer after the SSH update. The desktop AI agent example below describes a possible workflow. It was not a live test.

## How it works

The EC2 instance is your cloud computer. Its Linux timer starts checking about five minutes after startup, then checks roughly once a minute. On this host, it tries to warn after 30 idle minutes and normally requests shutdown after 45. Open SSH and AWS Session Manager connections, certain background jobs, and Linux idle locks can keep it awake. The host watches builds, AI agents, and training jobs. It also has a custom workload probe, a program that can tell the timer work is still running. The review confirmed that this probe is configured. [Timer settings](../src/ec2-idle.timer), [activity checks](../src/ec2_idle.py)

AWS hosts the PIN-protected wake page, so you can use it while the computer is off. You can check status, start or stop the computer, or use a schedule to start it. **Ready** on the wake page means the computer is running and has an IP address. The SSH helper separately waits for the connection port to respond. Idle settings live on the cloud computer. Changes to the wake page or API go through the CloudFormation setup file, which had 408 bytes of room left under the direct-upload limit at the reviewed version. [Wake page](../src/wake_ec2.py), [SSH helper](../src/ec2_up.py), [AWS setup file](../src/ec2-idle-stack.yaml)

## Example: an AI agent on your desktop runs work over SSH

The same example applies if the agent runs on another cloud machine. Suppose the agent starts a command on the EC2 instance and needs to wait 10 minutes, 15 minutes, or however long the task takes. The remote computer sees different signs of activity depending on how the agent connects.

| How the agent works | What the server sees |
|---|---|
| Starts a command and keeps the same SSH connection open while it waits | The signed-in connection keeps the server awake, even if the command prints nothing for a while. Once the connection closes and other work stops, a fresh idle countdown begins. |
| Disconnects, then makes a fresh SSH login to check progress every 10 or 15 minutes | Each successful login can reset the countdown, even if it closes between timer checks. Regular checks can keep the server running after the work is done if the agent continues checking. |
| Checks the AWS wake page or status API, or only tests whether the SSH port is open | Those checks do not count as signed-in SSH activity. If the command is still running in the background, the timer needs a separate sign that the work is active. |
| Starts a background job and goes away until it expects the result | The job needs to be covered by a workload check or an idle lock. Wrap important work in `systemd-inhibit --what=idle` so the lock lasts for the command's lifetime. This host's configured limit for idle locks is 12 hours. |
| Runs a one- or two-minute Codex or Claude Code task and leaves the agent open afterward | An open SSH connection protects the task while it runs. If the agent runs on the server without SSH, the timer looks for activity from the agent itself. An idle agent can be left open while the countdown resumes. |

**Practical recommendation.** If the agent can wait on the same SSH connection, let it do so until the command finishes, then close it. If the job must continue after disconnecting, use an idle lock for that command. If the agent logs in periodically for updates, have it stop checking once it knows the work is done. [How activity is detected](../WORKFLOW.md#what-counts-as-in-use)

## Priority findings

### 1. A short AI task can be missed near shutdown

A waiting agent server such as `codex remote-control` needs two busy readings in a row. A one- or two-minute task can fall between checks or spend much of its time waiting for a reply. The final shutdown check updates the same activity record as the regular check. In simulations, that allowed the server to stop after a first busy reading, or to count two readings within one timer run. The host logs show busy Codex activity resetting the timer. They do not show this problem cutting off a real task.

**Recommendation.** If the first busy reading comes at the shutdown deadline, give the task another regular check. Keep the last-minute safety check from changing the regular activity record. Verify that an agent left waiting after the task finishes still lets the countdown resume. [Agent activity and shutdown checks](../src/ec2_idle.py)

### 2. A broken email setting can prevent shutdown

The installer rejects an incomplete Amazon SNS topic, the destination AWS uses for warning emails. A manually edited topic can pass the timer's standalone check when no test email is requested. In simulations, the warning failed on every attempt and the timer never requested shutdown. The current host topic passed a format check, and the host logs show that AWS accepted a warning.

**Recommendation.** Use the same email destination check in the installer and the timer. Apply the warning retry limit to email failures so the server can still shut down. [Installer](../src/install_guest.sh), [email handling](../src/ec2_idle.py)

### 3. A wake check can undo a manual stop

The wake page and SSH helper keep asking AWS to start the server while they wait. In a simulation, a server that returned to **Stopped** after starting was still reported as **Starting**. A later request can try again, including after someone deliberately stops the server from another device.

**Recommendation.** Once AWS accepts the start, ask only for status. If the server returns to **Stopped**, show what happened and let the user choose whether to wake it again. If it was already stopping when the user first pressed **Wake**, finish waiting before sending the first start request. [Wake page](../src/wake_ec2.py), [SSH helper](../src/ec2_up.py)

### 4. Several correct PIN requests can temporarily lock the page

The wake page counts requests before checking the PIN. In the code, enough overlapping requests can trigger the shared 15-minute lock even when the PINs are correct. The review identified this by reading the code.

**Recommendation.** Keep a limit on how many requests can be checked together. Apply the longer lock based on confirmed wrong PIN entries. [PIN handling](../src/wake_ec2.py)

### 5. AWS errors can leave the user with a generic failure

A simulated AWS permission error escaped the usual status response. Some start errors can do the same, leaving the app or local AI agent with little guidance.

**Recommendation.** Use a consistent error message for status, wake, and stop. Explain whether to retry or check the AWS console, and keep sensitive details out of the response. [AWS request handling](../src/wake_ec2.py)

## Other findings

- **The setup check can overstate SSH access.** In simulations, an unrelated network endpoint hid a missing-route warning. A public access rule could also show a positive result for a server with no public IPv4 address. **Recommendation.** Check the route to this specific server and report when access could not be confirmed. [Setup checks](../src/discover.sh), [AWS connection requirements](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/eice-security-groups.html)
- **Reinstalling can change email behavior.** A reinstall can overwrite the warning retry limit and the time between emails. A separate tracking issue can make a later stop disappear from both the shutdown emails and the monthly count. **Recommendation.** Preserve existing email settings and keep track of each stop through delayed or failed checks. [Installer](../src/install_guest.sh), [notification tracking](../src/ec2_idle.py)
- **Some custom disk encryption keys cannot be entered.** The setup accepts one key and rejects valid AWS multi-Region key IDs. A permission for reading key details is also tied to a condition meant for granting access. The review did not establish a live startup failure from that permission issue. **Recommendation.** Accept valid keys for each disk and give any needed key permissions their own matching conditions. [Key settings](../src/ec2-idle-stack.yaml), [AWS multi-Region keys](https://docs.aws.amazon.com/kms/latest/developerguide/mrk-how-it-works.html), [AWS key permission conditions](https://docs.aws.amazon.com/kms/latest/developerguide/conditions-kms.html)
- **The wait setting can fail or run longer than promised.** A script can get an unexpected error by sending a list instead of a wait time, even on a status request. The SSH helper can also spend more than its overall time limit waiting for network operations. **Recommendation.** Validate the wait time for wake requests and give each network step only the time left. [Wake wait setting](../src/wake_ec2.py), [SSH timeout](../src/ec2_up.py)

## What was verified and what to test next

The original 126 automated tests and the setup-file, shell, documentation, and Linux service checks passed. During the host follow-up, the installed timer matched the updated code, and 129 tests passed. Temporary SSH keys on the host verified an open tunnel and a brief successful login. Codex and Claude Code were available, and the timer logs showed Codex activity resetting the countdown. The report's AWS findings rely on code review and simulations. The follow-up did not contact AWS or run a full shutdown and wake cycle. [Recorded test results](../TESTING.md)

The next useful live check is to use a second device. First, keep one SSH connection open while a quiet command runs for 10 or 15 minutes and confirm the timer keeps reporting it as busy. Next, close the connection, make one brief login, and verify that the countdown starts fresh. Finally, try a short remote AI task and leave the agent open after it finishes. Check that the work is protected and idle time starts counting once it is done. Use a test instance to try the case where the job starts just before shutdown. [Timer logs and troubleshooting](../RUNBOOK.md#-fix-a-problem)
