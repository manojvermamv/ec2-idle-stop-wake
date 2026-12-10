# EC2 Idle Stop and Wake release plan

The goal is to fix the nine findings in the [review](ec2-idle-stop-wake-review.md), install the combined guest code on this host in dry-run mode, and publish the tested code on GitHub. A dry run can log what would happen, but it must send no shutdown request or email.

## Work and checks

| Area | Change | Check |
|---|---|---|
| SSH and AI work | Keep the existing SSH reset. Read agent activity once per timer run and give a newly busy server another check at the deadline. | Test an open quiet SSH connection, a brief login, failed authentication, a one-minute agent burst, sustained work, and the idle period afterward. |
| Warning and stopped emails | Validate the SNS topic, bound warning retries, preserve custom warning settings, and keep each stop's email and count tied to its idle period. | Test invalid topics, failed delivery, reinstalls, delayed checks, and a return to activity. |
| Wake and stop | After a start is accepted, wait for status without starting again. Return clear errors for rejected or failed actions. | Simulate wake during shutdown, a failed boot, a later manual stop, denied AWS access, and a missing instance. |
| PIN handling | Count confirmed wrong PINs separately from valid requests. Keep the shared lock for repeated wrong PINs. | Test simultaneous valid requests, competing wrong attempts, an expired lock, and an unavailable counter. |
| Discovery and KMS | Report SSH access only when the target has a matching route. Accept multiple disk keys, including multi-Region key IDs, and separate their permissions. | Use simulated AWS responses for private IPv4, unrelated endpoints, and unreadable settings. Lint the AWS template and test old and new key inputs. |
| Waiting and timeouts | Validate the wait value only for wake requests. Give each SSH network operation the time remaining. | Test invalid JSON values, slow HTTP and TCP calls, and retry behavior. |
| Deployment and release | Update the existing guides and release notes. Install the guest in dry-run mode on this host, commit and push the combined changes, and publish after GitHub checks pass. | Check the installed service, clean diff, published commit, GitHub checks, and release artifact. |

## Three verification passes

1. Run focused regression tests for each finding and confirm they exercise the failure.
2. Run the full test suite, documentation checks, shell and template checks, and review the changes together.
3. Exercise the installed systemd service in dry-run mode and run realistic local SSH and timing scenarios. Keep dry-run mode on this host. Record what was checked and any GitHub or AWS steps that did not run.

Use the existing guide and review as references. Add no temporary test data, connection details, or credentials to the release.

## Host verification record

- The combined suite passed 158 tests. The documentation checker, CloudFormation lint, ShellCheck, Bash syntax, and systemd unit verification passed.
- The installed service runs in dry-run mode with separate state and an outbound IP block. The regular timer remains enabled.
- A temporary loopback SSH connection held a quiet command for 75 seconds. The installed timer reset the idle clock while it was connected. A separate dry-run check caught a successful short SSH command after it disconnected.
- A dry-run check with an elapsed idle deadline logged that it would request a stop and send the stopped email. It sent neither. No physical shutdown, manual stop, or production CloudFormation update was part of this verification.
- An accelerated dry-run timeline also verified a 15-minute open SSH connection and brief reconnects 10 and 15 minutes apart. None requested a stop.
- The first GitHub run found an SSH test fixture that depended on Python's file-stat handling. The fixture now supplies the simulated executable ownership directly, without relying on an OpenSSH installation in the container.

## Follow-up checks before enabling auto-stop

- Local regressions covered a newly seen agent at the shutdown deadline, a short SSH login during a timer check, and a journal timeout. A real loopback SSH login timed to finish during the final workload probe reset the clock in a network-blocked dry-run service.
- A separate idle dry run confirmed that a quiet host still logs that it would stop. The updated installed timer remains in dry-run mode.
- The wake page, API, and SSH helper tests simulated delayed AWS status updates and confirmed that an accepted wake does not send a second start request. The live AWS stack was not updated or tested with a real start or stop.

## Returning the host to live mode

- On December 10, the overnight journal showed simulated stop decisions and no real stop requests on that boot. The release test override was still in effect.
- The override was removed from the active service. The guest started a fresh idle countdown and completed its next scheduled check in live mode. The installed guest matches the follow-up source, and the AWS permission-only stop check passed.
- The install summary now reports a retained dry-run override or an outbound network block. A healthy scheduled timer alone does not confirm that it can stop an instance.
