# Agent-agnostic task protection plan

**Status:** Proposed. Implementation has not started.

**Goal:** Give any agent or script one simple way to keep a supported Linux EC2 instance awake for a specific command, then let the idle countdown resume when the task ends.

## Proposed design

Use the idle lock the timer already understands. Add an optional command installed alongside the guest timer.

```bash
ec2-idle-hold -- COMMAND ARGUMENTS...
```

The helper will run `systemd-inhibit --what=idle --mode=block` with a fixed, neutral label and the original arguments. It will run as the calling user. If the lock cannot be obtained, report the problem and leave the task unstarted. Normal SSH already protects an open connection. Idle lock checks work independently of the optional list of watched tools. [Existing idle lock reader](../src/ec2_idle.py), [systemd-inhibit](https://www.freedesktop.org/software/systemd/man/latest/systemd-inhibit.html)

Before relying on the helper on a host, confirm that a dry-run tick can see a lock taken by the ordinary task account. The operating system can grant a lock even where the timer cannot read it. On such a host, use an open SSH connection or the existing workload checks.

The direct `systemd-inhibit` command already works wherever the timer can see its locks. The helper makes the same operation easy to find and reuse. Another approach would try to classify every file read, write, and shell command. That would also see ordinary services doing work and miss agents waiting quietly for an answer. The proposed helper uses no new service, API, permission, or process monitoring.

For example, these planned commands both wrap one task. They use the same helper as any other program.

```bash
ec2-idle-hold -- codex exec 'Summarize this folder'
ec2-idle-hold -- agy -p 'Summarize this folder'
```

## What this protects

| Situation | Expected behavior |
|---|---|
| An agent on a desktop keeps one SSH connection open while waiting 10–15 minutes | Keep using the same SSH session. The connection already keeps the instance awake through a quiet command. |
| Any one-shot locally run agent or script, including one that waits online or uses host tools | Wrap the task command. The lock is held while the command runs and is released when it finishes or fails. No model, editor, or command name changes the rule. |
| A task needs to continue after SSH closes | Put the wrapper around the actual task inside an existing detached session, such as tmux, or an existing job supervisor. For queued work, put it around a command that waits for completion. A launcher that exits after queuing work releases its lock too soon. |
| An agent stays open waiting for its next request | Apply the lock to a task or a command that waits for that task. If an existing server has no command that waits for a task to finish, use the open SSH connection where available. Wrapping the whole server keeps the lock even while the server waits for its next request. |
| The task starts near shutdown or finishes between checks | The timer should check for an idle lock again after the slower activity checks and just before it decides to stop. If a short task starts and finishes entirely between checks, the idle countdown may continue from the earlier check. A lock taken after the last sample cannot cancel a stop already sent to AWS. |

The timer's existing age limit still applies. On this host the idle-lock limit is 12 hours. After that, the timer ignores the lock and applies its usual idle rules. A longer task needs a suitable existing limit or workload check. The command should keep its normal working directory, permissions, standard input and output, and ordinary numeric exit code. Check that cancellation releases the lock. Detached jobs should be canceled through the supervisor that owns the whole job. The lock applies to automatic idle shutdown. An explicit stop from the AWS wake page still takes effect.

## Implementation steps

- [ ] Add failing tests in `src/test_task_hold.py` for argument forwarding, a missing command, missing or refused lock support, nonzero task exit, and clean output with no wrapper banner. Forward a flag and an argument containing spaces. Use a temporary marker in the mocked test to show that the wrapper only starts the task after successful lock acquisition. Use the real host check to verify an ordinary user's lock.
- [ ] Add `src/ec2-idle-hold.sh` as a small shell helper. Require `--` before the command. Pass the original arguments directly and use fixed lock metadata so prompts, paths, and secrets do not appear in the timer's lock label. Do not interpret the command as shell code. The `.sh` source is picked up by the existing Bash syntax and ShellCheck jobs. The installed command has no extension.
- [ ] Add a failing guest test for a lock that starts during the final workload probe. In `src/ec2_idle.py`, recheck idle locks just before the stop decision. Verify that a newly held lock resets the idle state and that a fully idle check can still reach the dry-run stop.
- [ ] Update `src/install_guest.sh` to install `/usr/local/bin/ec2-idle-hold` alongside the timer, with root ownership and ordinary execute permission. Include it in installer backup, rollback, uninstall, and SELinux labeling. With local substitutes for system and AWS calls, test fresh install and reinstall, restoration of the previous helper on failure, cleanup on uninstall, and continued installation when the host lacks idle-lock support. Keep the usual installation command.
- [ ] Document one-shot, SSH, and detached-task examples in `SETUP.md` and `RUNBOOK.md`. Document the dry-run acceptance steps in `TESTING.md`. Preserve the existing fallback for hosts that cannot use idle locks.

## Host verification before deployment

The Ubuntu 24.04 EC2 host used during planning had `codex`, Google Antigravity CLI (`agy`), `systemd-inhibit`, and `systemd-run` on its command path. The shipped host idle-lock policy allows ordinary users to request an idle lock. Check effective permissions as the account that runs the task, since the installer's check runs with elevated privileges. The live timer returned to its normal settings after the v1.0.1 acceptance test. Use a separate, isolated dry-run service for any future feature test. [Antigravity CLI documentation](https://antigravity.google/docs/cli/headless/)

- [ ] Test the wrapper and installer locally. For host acceptance, stage copies of the helper and timer script outside the installed paths. Use separate temporary systemd units with outbound IP traffic blocked. Run the copied timer with `--dry-run` and a fresh state directory. Leave the scheduled host timer and installed files in place. The usual installer can check AWS permissions, send a setup email, or restart the timer, so use it only in the mocked installer test for this phase.
- [ ] Schedule the isolated observer before disconnecting. Then run a harmless command that reads and writes temporary files and waits quietly across two checks in a temporary unit running as the ordinary host user. Disable watched tools and the custom workload probe in the observer. Close all SSH and Session Manager sessions before the first sample and reconnect only after the post-exit idle sample. Require two lock-attributed checks, lock removal at task exit, and a fresh idle countdown. Repeat with cancellation through the job's supervisor.
- [ ] In local tests, simulate a command that exits before a regular tick, a lock that appears during the final workload probe, two overlapping tasks, foreground Ctrl-C, a queued command that exits early, and a host that refuses the lock. Verify that either of two overlapping locks keeps the hold in place until both are gone. Use a simulated clock to verify that a lock exactly at the age limit still counts and a lock older than the limit does not. A lock sampled before the dry-run stop decision must prevent it. A lock that arrives after the last sample cannot change the decision already made.
- [ ] Use Codex and Antigravity as examples of one-shot commands. Check availability and command syntax without issuing prompts. Real agent tool calls are a separate test from task lifetime and would require an approved workload and credentials.
- [ ] Before any release decision, run the full test suite, shell checks, and the docs checker. Save the dry-run results and remove the isolated test service.

## Review rounds

1. The design review confirmed the existing idle lock is enough for a command that stays alive. It narrowed the helper to one task under the calling user's account.
2. The edge-case review added the last-moment lock check and tests for cancellation, overlapping tasks, lock expiry, and installer rollback.
3. The host review added the Codex and Antigravity examples, required proof that an ordinary user's locks are visible, and moved host acceptance into isolated dry-run services.
