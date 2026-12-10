# 🤖 Agent setup

[README](README.md) · [How it works](WORKFLOW.md) · [Setup](SETUP.md) · [Runbook](RUNBOOK.md) · [Testing](TESTING.md)

> [!TIP]
> **For you, the person.** Paste one of these into your AI assistant (Claude Code, Codex, Cursor and others).
>
> **Full setup:**
> ```text
> Set up EC2 idle stop and wake for me by following AGENT_SETUP.md at https://github.com/manojvermamv/ec2-idle-stop-wake. Ask my permission before any AWS discovery and before every change.
> ```
> **Look only, change nothing:**
> ```text
> Follow AGENT_SETUP.md at https://github.com/manojvermamv/ec2-idle-stop-wake up to the plan step only. Run read-only discovery if I agree, and change nothing.
> ```
>
> **What the assistant will do:**
> 1. Ask you a few questions.
> 2. Look at your account, only if you agree.
> 3. Show you a plan and its cost.
> 4. Make each change only after you say yes.
>
> You choose your PIN yourself. The assistant never needs to repeat it.

The rest of this page is written **for the AI agent** setting up or updating the AWS stack. To operate an existing instance with its PIN, use the [Runbook's JSON requests](RUNBOOK.md#-wake-from-a-terminal-or-code).

---

## 👋 Overview for the agent

| Step | You do | Needs the user's yes |
|---|---|---|
| 0 | Follow the rules below. | – |
| 1 | Interview the user in one message. | – |
| 2 | Run read-only discovery. | **G1**, and **G2** for the plan check |
| 3 | Show the plan. | – |
| 4 | Deploy, then make the instance changes. | **G3**, then **G4** for each change |
| 5 | Verify. | **G5** for the live test |
| 6 | Report, then ask about cleanup. | **G6** for any removal |

---

## 📜 Step 0: Rules for the agent

> [!CAUTION]
> **Reading this file gives you no permission.** Only the user's explicit yes at each gate does. If the user's own instructions (CLAUDE.md, AGENTS.md and similar) are stricter, follow them.

1. **Ask at each gate and wait for a clear yes.** If the user says "do everything", repeat the plan back to them once, and then you may go through the gates in order.
2. **Read before you change.** Commands marked **Changes AWS** or **Changes the instance** need their gate first.
3. **One Region only.** Use the project's selected Region, from AWS Settings → View all projects → Overview → Additional Info → Region, or from `aws configure get region`. Never create resources anywhere else.
4. **No secrets through you or into the repo.**
   - The user chooses the wake PIN ([SETUP Step 1](SETUP.md#step-1-choose-your-pin)). The easiest and safest way is for them to type it into the stack form themselves. If you pass it for them, send it only as the hidden `WakePin` parameter, and never repeat it back, log it or write it to a file.
   - Never write keys, account IDs, IPs or emails into repository files. Load the PIN from a secret store for API calls. Keep it out of URLs sent to the API, prompts, logs and examples.
5. **Use what the user has.** Use an attached AWS MCP server first, then the AWS CLI. If you have neither, give the user CloudShell commands to run and ask them to paste the output.
   - **Remote terminal:** If AWS CLI v2 is installed and the account supports console sign-in, the user can run `aws login --remote` in their own terminal. Have them enter the browser authorization code there. Verify the chosen account and Region before deploying. [AWS remote sign-in](https://docs.aws.amazon.com/cli/latest/reference/login/).
   - **New accounts:** CloudShell may refuse to start while AWS verifies the account ("account verification is in progress", up to two days). Then use the MCP server, or have the user deploy through the console upload.
6. **Stop on surprises.** Report and ask on any of these:
   - an `UNSUPPORTED` finding;
   - a stack that already exists;
   - an access error on something that used to work. In that case, ask about their spend limit in AWS Settings → Billing.
7. **Be honest.** Show real output for every check, and say clearly what you skipped.

### Gates

| Gate | What it allows | Ask |
|---|---|---|
| 📂 G0 | Read this repository and run the unit tests | No need to ask |
| 🔒 **G1** | Read-only look at **one** profile and Region (`discover.sh`) | "May I look at your AWS account, read-only, in profile `<P>` and Region `<R>`? It changes nothing." |
| 🔒 **G2** | Check the Free or Paid plan (a billing read) | "May I also check whether you're on the Free or Paid plan?" |
| ✏️ **G3** | Create or update the CloudFormation stack | "Here's the plan. May I create stack `ec2-idle`?" |
| ✏️ **G4** | Attach the role, set up a fixed IP, open temporary SSH access, install the timer | Ask **each** one separately. Any temporary SSH rule must be removed again when you're done (`temp_ssh.sh close`, or the API equivalent). Keep it short: 30 minutes unless the user wants longer. `temp_ssh.sh` is a bash script, so on Windows use Git Bash or WSL. |
| ✏️ **G5** | The live test, which stops the instance | "May I run the live test? Your instance will stop. Please save your work." |
| ✏️ **G6** | Remove resources | Only when the user asks. Confirm each item. |

---

### Autopilot defaults

If the user says "use the defaults", or leaves a question unanswered, take the **Default** in the interview below and carry on. The gates above still apply, so you still ask before each AWS action. Write what you assumed into the plan, so they can change it before G3.

| Setting | Default used | Where it goes |
|---|---|---|
| Idle times | warn 30, stop 45 minutes | `WarnMinutes`, `StopMinutes` |
| Email | none. This is the one thing worth asking, because warnings need it | `NotificationEmail` |
| IP address | keep the existing one, otherwise a changing IP | – |
| Daily start | off | `WorkHoursStart` |
| Long jobs | none. Offer `--watch` (builds, agents, training) first, and `--probe` for anything else | `--watch`, `--probe` |
| Backup alarm | off | `BackupAlarmHours` |
| Shell and guest uptime | keep the existing shell. Use Session Manager if SSH is unavailable or if the user wants uptime and the guest is not already managed. | `EnableSessionManager` |
| Temporary SSH rule | their IP only, for 30 minutes | `temp_ssh.sh --minutes` |
| SSH login name | from the image: `ubuntu`, `ec2-user` or `admin` | `SshUser` |

---

## 🗣️ Step 1: Interview

Ask only what discovery can't answer, all in **one message**, and show the default for each question:

| # | Question | Default |
|---|---|---|
| 1 | Which AWS profile and Region? May I look, read-only (G1)? Check your plan type (G2)? | Default profile, selected Region, G1 yes, G2 no |
| 2 | Which instance? Skip this if discovery finds only one. | – |
| 3 | Email for warnings? | None |
| 4 | Fixed IP (about US$3.65/month) or changing IP (free)? **Skip this if discovery shows an Elastic IP is already attached.** Keep it, and never allocate a second one. | Changing, or keep the existing one |
| 5 | Start automatically on work days? If yes, which days, what time and which time zone? (It becomes one setting, for example `cron(0 9 ? * MON-FRI *)\|Asia/Kolkata`.) | Off |
| 6 | Anything that must keep running after you disconnect (agents, builds, training)? | None |
| 7 | Optional backup alarm that emails you if the idle timer ever stops working (free, off by default)? If yes: how many quiet hours (try 4)? It emails only, and needs an email address. | Off |
| 8 | How will you connect: wake page, terminal, or automatic SSH? **How do you get a shell on the instance today?** (SSH, EC2 Instance Connect, an endpoint, Session Manager.) The installer must run there. If they have no way in, offer **Session Manager** (`EnableSessionManager=yes`, nothing to open) before a temporary SSH rule. | Wake page and terminal. Session Manager if there's no shell. |
| 9 | Idle times? (They become `WarnMinutes` and `StopMinutes`.) | Warn at 30, stop at 45 |

---

## 🔍 Step 2: Discovery (needs G1)

**▶ Run in:** CloudShell, or your AWS access · 🔒 **Changes nothing**

```bash
git clone https://github.com/manojvermamv/ec2-idle-stop-wake.git && cd ec2-idle-stop-wake/src
bash discover.sh --region <REGION>                           # lists the instances
bash discover.sh --region <REGION> --instance <INSTANCE_ID>  # the 5 setup-blocking checks
aws freetier get-account-plan-state --region us-east-1       # Free or Paid plan, only with G2
```

`discover.sh` checks: EBS root disk, not Windows or Spot, instance metadata on, existing role, and the Elastic IP and SSH route. It does not check the existing stack or the disk's encryption key. Use the API calls below for those.

<details>
<summary>The same checks as individual API calls (for MCP servers or SDKs)</summary>

| Purpose | API calls |
|---|---|
| Who is signed in | `sts:GetCallerIdentity` |
| Instances | `ec2:DescribeInstances` |
| OS and login name | `ec2:DescribeImages` (name contains `ubuntu`, `al2023`/`amzn` or `debian`) |
| Existing role | `iam:GetInstanceProfile` |
| Fixed IP | `ec2:DescribeAddresses` |
| SSH exposure | `ec2:DescribeSecurityGroupRules` for the instance's groups. For port 22 (or protocol `-1`), look at **all** sources: CIDRs, prefix lists and referenced groups. Only CIDRs and prefix lists can reach the instance from outside. |
| Instance Connect route | `ec2:DescribeManagedPrefixLists` (name `com.amazonaws.<REGION>.ec2-instance-connect`) and `ec2:DescribeInstanceConnectEndpoints` |
| Windows and Mac | `Platform` = `windows` in `ec2:DescribeInstances`, or an instance type starting with `mac`, means `UNSUPPORTED` |
| Can it stop and start? | `ec2:DescribeInstanceAttribute` (`disableApiStop` must be false), `ec2:DescribeTags` (a tag `aws:autoscaling:groupName` means `UNSUPPORTED`), `ec2:DescribeInstanceTypes` (`InstanceStorageSupported` means local disks lose their data on every stop) |
| Disk encryption | `ec2:DescribeVolumes` plus `kms:DescribeKey`. Check every attached volume. Use the distinct customer-managed key ARNs in the instance's Region. |
| Existing stack | `cloudformation:DescribeStacks` |
| Plan, G2 only | `freetier:GetAccountPlanState` |

</details>

**What to do with the findings**

| Finding | Do |
|---|---|
| `UNSUPPORTED` | Stop. Explain that this instance can't be stopped and started. |
| `CHECK` | Ask the user to confirm. For "no SSH route from outside", ask how they reach the instance. Offer Session Manager (`EnableSessionManager=yes`) first, or a temporary port 22 rule for their IP (/32) with `temp_ssh.sh` as a separate G4 action, and remove it afterwards. |
| `KEEP` | Keep it as is, for example an Elastic IP that's already attached. Skip SETUP Step 3b. |
| `NOTE` | Show it in the plan, for example "your existing role `<ROLE>` will get the stack's policy added". |
| `FIX` | Explain the fix. Making the change itself needs G4. |
| `SET` | From your own API check of the disk's encryption key (`discover.sh` doesn't print it). Set `EbsKmsKeyArn` for one key or `EbsKmsKeyArns` for a comma-separated list. Keep any existing legacy value during an update. |
| `RECOMMEND` | Mention it once. Don't change security groups unless asked. |
| Stack already exists | Ask: update it, or use a new stack name? |

---

## 🗺️ Step 3: Plan

Show this, filled in, and then wait for G3:

```text
PLAN: EC2 idle stop and wake
Region:   <REGION>            Account: <ACCOUNT_ID>
Instance: <INSTANCE_ID> (<NAME>, <OS>, <TYPE>)
Stack:    ec2-idle (new | update)

Creates:  wake page and JSON API (Lambda + link), PIN counter, permissions, 14-day logs
          read-only Systems Manager command for Linux uptime
          warning + stopped emails, subscription [if email]
          work-hours start <CRON>|<TIME_ZONE>   [if schedule]
          backup alarm, email only              [only if the user turns it on]
          new instance role                     [if none exists]
Modifies: existing role <ROLE> gets the stack policy added  [if a role exists]
Settings: <exact parameter list; show WakePin as <hidden>>
Then ask separately: attach role? fixed IP (or: keep existing EIP <IP>)?
          temporary SSH access (if no route)? install the timer?
Cost:     about US$0 for the AWS pieces; compute only while running;
          new fixed IP about US$3.65/month if chosen (README, Costs)
Expect:   a first test cycle sends 3 emails: setup test, one warning, one "stopped".
          Only if the optional backup alarm is on: an extra "ALARM" email within about
          20 minutes of deploy when the instance is already idle. That is normal.
```

---

## ⚙️ Step 4: Set it up

| # | Gate | Do | You should see |
|---|---|---|---|
| 4.1 | – | Have the user generate a random PIN in their password manager and enter it in the stack form, or use an approved secret store for programmatic deployment. | The PIN stays outside chat and the repo |
| 4.2 | G3 | Deploy with the planned settings. For an update, review the change set and keep existing parameters unless the plan changes them. See SETUP Step 2 or the recipe below. | `CREATE_COMPLETE` or `UPDATE_COMPLETE` |
| 4.3 | – | Read the outputs: `WakePageUrl`, `OneTapBookmark`, `TerminalWakeCommand`, `AlertTopicArn`, `GuestInstallCommand`, `ConnectInBrowser`, `TemporarySshCommand`, `AttachRoleCommand`. | An outputs table |
| 4.4 | – | Ask the user to confirm the subscription email **now, before 4.7**, and wait for their "done". If they turned on the backup alarm, mention that an "ALARM" email may also arrive (see the plan). | The user confirms |
| 4.5 | G4 | Attach the role, if `AttachRoleCommand` exists: `ec2:AssociateIamInstanceProfile`. Then **wait about 60 seconds** for it to take effect. | `"State": "associating"` |
| 4.6 | G4 | Set up a new fixed IP, if chosen (SETUP Step 3b). Skip if one is already attached. | The fixed IP |
| 4.7 | G4 | Get a shell on the instance first (SETUP Step 4): Session Manager, the way they already use, or `bash temp_ssh.sh open <INSTANCE_ID> --minutes 30` (run from the user's own computer, or with `--ip` if you run it elsewhere, because it opens the address it runs from). The API equivalent is `ec2:AuthorizeSecurityGroupIngress` for their IP as a /32 on port 22, tagged `Purpose=ec2-idle-temp`. Then **on the instance**, never on the user's computer: `git clone https://github.com/manojvermamv/ec2-idle-stop-wake.git`, then `cd ec2-idle-stop-wake/src`, then `GuestInstallCommand` (it runs `install_guest.sh` and already includes `--topic`, `--wake-url`, `--warn` and `--stop`), adding `--watch`, `--probe` and `--name` if wanted. If you have no shell on the instance, give the user these exact commands for their terminal (SSH, Instance Connect or Session Manager). | `All checks passed.` then `Installed.` |
| 4.7b | – | Confirm on the instance: `systemctl list-timers ec2-idle.timer --no-pager`. "0 timers listed" means the install didn't happen there. If the user reports success, still ask for this output. | One timer listed |
| 4.7c | G4 | If you opened temporary SSH access, remove that rule now: `bash temp_ssh.sh close <INSTANCE_ID>`, or `ec2:RevokeSecurityGroupIngress` by rule ID. Check with `bash temp_ssh.sh status <INSTANCE_ID>`. | "no temporary rule is open" |
| 4.8 | – | Set up the chosen way to connect (SETUP Step 5). Edit SSH config only with the user's OK, and never inside the repo. | `ssh -G <alias>` shows the setting |

<details>
<summary><b>Deploy recipe for MCP servers and SDKs</b> (no <code>aws cloudformation deploy</code>)</summary>

1. **Template.** Use the exact committed bytes of `src/ec2-idle-stack.yaml`, with LF line endings. The repository's `.gitattributes` keeps it LF even on Windows. Check that it fits the 51,200-byte inline `TemplateBody` limit. If your tool can't read local files, embed the text in the call **as a raw string** (in Python, `r'''…'''`), because the template contains backslashes that a normal string would change. Check the length (it should match the file's size in the repository, with no `\r` characters) before sending.
2. **Create.** `cloudformation:CreateStack` with:
   - `StackName=ec2-idle`
   - `TemplateBody=<template>`
   - `Capabilities=["CAPABILITY_IAM"]`. The IAM resources are unnamed and there's no transform, so this is enough.
   - `OnFailure=ROLLBACK` (`CreateStack` only)
   - `Parameters=[{ParameterKey, ParameterValue}, …]`. Pass empty optional values as `""`.
   - For an existing stack, create and review an update change set before executing it. Use `UsePreviousValue=true` for parameters you are keeping, including the PIN.
3. **Wait.** Poll `cloudformation:DescribeStacks` every 15 to 30 seconds until `CREATE_COMPLETE` or `UPDATE_COMPLETE`. Some MCP servers return before a long call finishes. If a call seems to hang, poll its task (for example `get_tasks`) or re-query the stack instead of sending it again. On `ROLLBACK_*`, read `DescribeStackEvents` for `ResourceStatusReason`, report it, and don't retry by yourself.
4. **Outputs.** Read them from `DescribeStacks` → `Stacks[0].Outputs`.
5. **Attach the role.** `ec2:AssociateIamInstanceProfile` with `InstanceId` and `IamInstanceProfile={"Name": "<profile from AttachRoleCommand>"}`. Check first with `DescribeIamInstanceProfileAssociations` that nothing is attached already.
6. **Check the wake page.** `lambda:GetFunctionUrlConfig` should show `AuthType NONE`. An HTTPS `GET` with `Accept: application/json` returns the API guide. Status, wake, idle timer reset, and stop for the actual instance require a PIN in the request body.

</details>

---

## ✅ Step 5: Verify

| Check | Gate | How | Pass |
|---|---|---|---|
| Wake page answers | – | Open **WakePageUrl** and send a separate `GET` with `Accept: application/json` | Browser page and JSON action list |
| PIN works | – | The user selects **Check status**, or uses the JSON `status` action with their secret | EC2 state and connection details |
| Uptime, if enabled | – | While running, compare **Uptime** or `uptimeSeconds` with `/proc/uptime` on the guest | Time since Linux boot matches at the time of the check |
| Auto-stop status | – | With the guest online in Systems Manager, select **Check status** or use JSON `status` | **Auto-stop** shows the host's estimate or a state such as **On hold** |
| Timer reset confirmation | – | Open the **Auto-stop** reset prompt and cancel it | The page sends no reset |
| Manual stop confirmation | – | From **Check status**, open the **Stop instance** prompt and cancel it | EC2 stays running |
| Instance check | – | [TESTING Level 4](TESTING.md#-level-4-instance-check) | `All checks passed.` |
| Timer is on | – | `systemctl list-timers ec2-idle.timer --no-pager` | Next run within 1 minute |
| Live test | G5 | [TESTING Level 5](TESTING.md#-level-5-live-acceptance-cycle) | Email, stopped, woke, files intact. Confirm any real manual stop separately. |

---

## 📦 Step 6: Hand-off report

Finish with this. Show real values in chat only, never in repo files.

```text
DONE: EC2 idle stop and wake
Wake page:      <WAKE_URL>  (bookmark it; your PIN is in your password manager)
Terminal wake:  curl -d pin=<PIN> -d action=wake <WAKE_URL>
JSON API:       same URL (status, wake, timer reset, confirmed stop). PIN from secret storage.
Auto-stop:      warn at <W> min, stop at <S> min; long-job check: <WATCH GROUPS and/or PATH | none>
Schedule:       <CRON|TIME_ZONE | off>     IP: <FIXED_IP | changes each start>
Email:          <EMAIL | none> (confirmed: yes/no)
Verified:       <checks that passed; anything skipped>
Created:        stack ec2-idle (+ role, + fixed IP if any)
Undo:           RUNBOOK.md, "Remove everything"
```

Then ask: **"Keep everything, or remove anything we created today?"** This is G6.
