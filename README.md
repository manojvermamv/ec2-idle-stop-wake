# EC2 Idle Stop and Wake

**Stop your EC2 instance when it's idle and wake it when you need it.**

Your EC2 instance (a computer you rent from AWS) turns itself off when you stop working, and it turns back on with one tap from any browser, phone or terminal. You set it up once, and nothing has to keep running on your own computer.

[![Tests](https://github.com/manojvermamv/ec2-idle-stop-wake/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/manojvermamv/ec2-idle-stop-wake/actions/workflows/ci.yml) ![Setup](https://img.shields.io/badge/setup-one%20time-0972d3) ![AWS Free plan](https://img.shields.io/badge/AWS%20Free%20plan-compatible-037f0c) ![Python](https://img.shields.io/badge/python-3.6%2B-3776ab) ![Client tools](https://img.shields.io/badge/client%20tools-none%20required-5f6b7a)

> [!TIP]
> **In short**
> - **Stops by itself.** The default is 45 idle minutes. If you set up email, you can get a warning at 30 minutes and a "stopped" message with your wake link. The first idle check runs about 5 minutes after boot.
> - **Wakes from anywhere.** A PIN-protected page, a terminal command, or an optional schedule.
> - **Saves money.** About two-thirds less than leaving it on all the time, for a typical weekday routine.

---

## ☀️ A normal day

| When | What happens | What you do |
|---|---|---|
| 🌅 Morning | The instance starts, from your schedule or when you tap **Wake** on your bookmarked page. | Open your editor or terminal and connect as usual. |
| 💻 While working | An authenticated SSH or Session Manager connection keeps it running, even while you're waiting for a quiet command to finish. | Leave the connection open while you work. |
| ✉️ After about 30 idle minutes | If you set up email, the timer can send a warning. | Reconnect if you still need the instance. |
| 💤 After about 45 idle minutes | It requests a stop. Your files on EBS (the persistent disk) stay saved. | Use the wake page when you need it again. |

---

## ✨ What you get

| | Feature | What it means for you |
|---|---|---|
| 💤 | **Stops by itself** | A tiny timer inside the instance checks every minute and stops it after 45 idle minutes. It's lightweight enough for the smallest instance and stays out of the way of heavy workloads. No other machine is involved. |
| 🌐 | **Wake page** | Enter your PIN to wake the instance or check its state and IP address. When the host reports its timer status, you can see the estimated time left and confirm a reset from the **Auto-stop** card. The page also shows uptime, a copyable SSH command, and a confirmed **Stop instance** action. |
| ⌨️ | **Terminal and JSON API** | Use a terminal or the PIN-protected JSON API from scripts and AI agents to check status, wake, reset the idle timer, or stop the instance. See the [Runbook](RUNBOOK.md#-wake-from-a-terminal-or-code). |
| ⏰ | **Work-hours start** (optional) | It starts on a timetable you choose, for example 9:00 on weekdays. |
| 🛡️ | **Protects your work** | SSH connections, including those from editors, and Session Manager keep it awake. For work that continues after you disconnect, use the optional `--watch` check for recognised tools, a Linux idle lock, or your own workload check. |
| 🧯 | **Safe by design** | Random internet traffic can't keep it awake, a broken email can't stop it from stopping, and an optional backup alarm can tell you if the timer ever stops working. |
| 💾 | **Keeps files on EBS** | Stopping ends running programs. Files and settings saved on EBS are available when the instance starts again. |

`--watch` uses process names and activity. It can miss an unrecognised AI tool or an agent waiting quietly after you disconnect. A brief successful SSH login resets the clock when the system log records it, even if you disconnect before the next check. See [what counts as in use](WORKFLOW.md#what-counts-as-in-use) for details.

This is what the terminal wake looks like:

```text
$ curl -d pin=<PIN> -d action=wake <WAKE_URL>
state: running
ready: yes
public_ip: 203.0.113.24
private_ip: <PRIVATE_IP>
ssh: ssh ubuntu@203.0.113.24
progress:
    0s  stopped
    2s  start requested, now pending
   24s  running
   26s  ready
```

---

## 📬 Emails you'll get

Never more than these, so your inbox stays quiet:

| Email | When | How often |
|---|---|---|
| **"… will stop in 15 minutes"** | After 30 minutes with no activity | **At most once per hour**, even if you come and go |
| **"… has stopped"** | After the idle timer requests a stop, with your **wake page link** and a ready-to-copy wake command | **Once per idle stop** |
| **"Idle stop is set up"** | When you first install, or change the email topic | Once |
| **"… idle stop is still working"** | The first time the instance is running in a new month. It's a short "still alive" note, so silence never hides a broken timer. Turn it off with `--monthly-email off`. | **Once a month**, and only if you set up emails |
| **AWS "ALARM"** (optional backup alarm, **off by default**) | Only if you turn it on: after hours of quiet running, for example an editor left open or a broken timer. | Once per incident |

Email trouble never blocks the stop, so a broken email setup can't leave the instance running and costing money.

---

## 🚀 Get started

Set it up yourself, ask an assistant to help, or check your account first.

| Way | Good for | Time |
|---|---|---|
| 🤖 **[Let an AI agent do it](#-let-an-ai-agent-do-it)** | You use Claude Code, Codex, Cursor or a similar assistant. It asks before every step. | About 10 min |
| 🧭 **[Follow the guide yourself](SETUP.md)** | You'd rather click through the AWS console. Every step is explained. | About 15 min |
| 🔍 **[Just check my account first](SETUP.md#step-0-plan-your-setup)** | You want to see what you have before deciding. It changes nothing. | About 2 min |

For a versioned download, use the [latest GitHub release](https://github.com/manojvermamv/ec2-idle-stop-wake/releases/latest). To update an existing installation, follow [Update the project](RUNBOOK.md#update-the-project).

### 🤖 Let an AI agent do it

Copy this into your AI assistant:

```text
Set up EC2 idle stop and wake for me by following AGENT_SETUP.md at https://github.com/manojvermamv/ec2-idle-stop-wake. Ask my permission before any AWS discovery and before every change.
```

The assistant will:
1. Ask you a few questions.
2. Look at your AWS account, read-only and only if you say yes.
3. Show you a plan with the costs.
4. Change things only after you approve each step.

To only look and change nothing, use:

```text
Follow AGENT_SETUP.md at https://github.com/manojvermamv/ec2-idle-stop-wake up to the plan step only. Run read-only discovery if I agree, and change nothing.
```

> [!NOTE]
> You choose your **PIN**, the password for your wake page, and type it into the stack form yourself. The assistant never needs to see or repeat it.

---

## 🧭 How it works

```mermaid
flowchart LR
    You["🧑 You, on any device"] -->|"enter PIN"| Page["🌐 Wake page and API<br/>(runs in AWS)"]
    Clock["⏰ Work-hours schedule<br/>(runs in AWS)"] -->|"start"| EC2
    Page -->|"check, start, stop or reset idle timer"| EC2["🖥️ Your EC2 instance"]
    EC2 -->|"idle 30 min: email"| You
    EC2 -->|"idle 45 min: stops itself"| EC2
```

- ☁️ **Waking** happens in AWS, so it works even when your computer is off.
- 💤 **Automatic stopping** runs inside the instance. The page and API also support a confirmed manual stop.
- ⏱️ **Uptime and auto-stop status** come from the Linux guest when it is online in AWS Systems Manager. Select **Check status** to refresh the estimate.
- 🔌 **Ready** means EC2 is running and has an IP address. The optional SSH helper also checks that the SSH port answers before connecting.
- 📖 **Details:** the full picture, with the reasons behind each choice, is in **[WORKFLOW.md](WORKFLOW.md)**.

---

## 💰 Costs and savings

AWS charges **nothing extra for stopping and starting**. You pay the normal rates for what runs.

| What | Cost |
|---|---|
| 🖥️ **Computer time** | Only while running, billed per second with a one-minute minimum per start. |
| ⏳ **Wind-down time** | About 45 minutes after you finish, roughly US$0.09 in the example below. |
| 💾 **Disk storage** | All month, even while stopped. |
| 🌍 **Fixed IP address** (optional) | About US$3.65/month. Without one, the address changes at each start and the wake page shows the new one. |
| ✉️ **Email, wake page, schedule, optional alarm** | Expected US$0. Normal use fits inside the AWS free allowances. |
| 🔢 **Wrong-PIN counter** (DynamoDB) | Well under US$0.01 a month for normal use. It's billed per request, and a successful request normally only reads the counter. |

<details>
<summary><b>Price details and links</b></summary>

| Item | Free allowance or price |
|---|---|
| EC2 compute | Per second, one-minute minimum per start. Nothing while stopped. [EC2 billing](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/how-ec2-instance-stop-start-works.html) |
| EBS disk | Charged all month. [EBS pricing](https://aws.amazon.com/ebs/pricing/) |
| Public IPv4 | An Elastic IP is charged every hour. An auto-assigned IP is charged only while running. [VPC pricing](https://aws.amazon.com/vpc/pricing/) |
| SNS email | The first 1,000 emails each month are free. [SNS pricing](https://aws.amazon.com/sns/pricing/) |
| Lambda wake page | The first 1 million requests and 400,000 GB-seconds each month are free. [Lambda pricing](https://aws.amazon.com/lambda/pricing/) |
| EventBridge Scheduler | The first 14 million runs each month are free. [EventBridge pricing](https://aws.amazon.com/eventbridge/pricing/) |
| CloudWatch alarm (optional) | The first 10 alarms are free. [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| DynamoDB (wrong-PIN counter) | On-demand, billed per request. A successful request normally only reads the counter. [DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/on-demand/) |
| CloudFormation | No charge. |

</details>

### Example: `m7i-flex.large` with US$200 in credits

| How you use it | Per month | US$200 lasts about |
|---|---:|---|
| 🔴 Left on all the time | **US$95.83** | 2 months |
| 🟡 8 hours every day, then auto-stop | **US$40.31** | 5 months |
| 🟢 8 hours on weekdays, then auto-stop | **US$31.49** | 6 months, the full [AWS Free plan](https://aws.amazon.com/free/free-tier-faqs/) period |

The example assumes:
- US$0.1197 per hour.
- US$8.45/month for a 50 GiB disk and a fixed IP.
- 45 wind-down minutes per session.

Your Region's prices may differ. [EC2 pricing](https://aws.amazon.com/ec2/pricing/on-demand/)

Want a safety net? You can get an email if your AWS bill goes over a number you choose. It takes two minutes and isn't part of the stack: [set a spend alert](SETUP.md#-optional-set-a-spend-alert).

> [!IMPORTANT]
> ⚠️ **What uses extra credit:**
> - An editor window left open, because it counts as working.
> - Long jobs you've marked as "keep awake" (your own check or `--watch`).
> - The 45-minute wind-down after each session.
>
> Run one [full test](TESTING.md#-level-5-live-acceptance-cycle) before relying on the savings.

---

## 🔐 Is it safe?

- 🔑 **Use a long, random PIN.** A valid PIN lets someone start or stop the instance, reset its idle timer, and see state and connection details. SSH and Session Manager require their own credentials.
- 🔒 **Wrong guesses lock the page.** Five wrong PINs lock it for 15 minutes, including for you. The page denies requests when it cannot check the lock. You can still start the instance from the EC2 console or clear the lock from your AWS account. See [locked out or forgot your PIN](RUNBOOK.md#-locked-out-or-forgot-the-pin).
- 🤫 **CloudFormation masks the PIN in stack parameters.** The function reads it from a Lambda environment variable. Restrict who can read the function configuration. A saved browser PIN or a one-tap bookmark contains the PIN, so use those options only on a device you control.
- 🧩 **AWS permissions are scoped to this instance.** The wake Lambda can start or stop it and uses a fixed Systems Manager document to read guest status or request a timer reset. The idle timer can stop its own instance.
- 🤖 **AI agents need your yes for every change.** Reading the docs gives them no permission. See the [agent rules](AGENT_SETUP.md#-step-0-rules-for-the-agent).
- 🚪 **Tip:** limit who can reach your instance's SSH port to your own IP address. The discovery check warns you if it's open to everyone.

---

## ✅ What you need

| You need | Notes |
|---|---|
| 🖥️ An EC2 instance with an **EBS disk** | Most instances have one. It needs Linux with systemd and Python 3.6 or newer. The installer installs Python for you if it's missing. |
| ☁️ Access to the **AWS console** | Its built-in terminal, **CloudShell**, can do the AWS work, so you install nothing on your computer. On a brand-new account CloudShell may not open for up to two days. The setup guide has console steps for that. |
| 🔐 A way to get a **shell** on the instance, once | SSH, EC2 Instance Connect, or Session Manager (the stack can switch it on for you). The setup check tells you what's missing. |

🚫 **Not supported:** Windows and Mac instances, instances with no systemd (Alpine, containers, Bottlerocket), instance-store root disks, members of an Auto Scaling group, and non-persistent Spot Instances. The setup check flags these before anything is changed.

### Supported stack setups

Each CloudFormation stack manages one existing EC2 instance in the same AWS Region. Use the same template for these setups:

| Your setup | What to choose |
|---|---|
| Instance with no AWS role | Leave `InstanceRoleName` empty. The stack creates a guest role and shows the command to attach it. |
| Instance with an existing AWS role | Set `InstanceRoleName`. The stack adds the guest permissions to that role. |
| Session Manager access | Set `EnableSessionManager=yes` with a stack-created role. With an existing role, grant Systems Manager access separately. |
| EBS disks encrypted with your own AWS KMS keys | Set `EbsKmsKeyArn` and use `EbsKmsKeyArns` for additional key ARNs in the instance's Region. Both fields accept multi-Region key ARNs. |
| Optional extras | Add email, a work-hours start schedule, or a backup alarm. The backup alarm needs an email address. |

Run the read-only [setup check](SETUP.md#step-0-plan-your-setup) to check for stop protection, local disks, and connection or permissions issues before deploying.

### Which systems have been tested?

| Level | Systems |
|---|---|
| Tested end to end on a real instance | Ubuntu 24.04 on x86_64 (Sydney) |
| Installer and unit tests pass in CI containers (x86_64) | Ubuntu 20.04, 22.04, 24.04 and 26.04. Debian 12 and 13. Amazon Linux 2 and 2023. Rocky, AlmaLinux and Oracle Linux 8 and 9 (AlmaLinux also 10). CentOS Stream 9. Fedora (latest). openSUSE Leap 15.6. Arch Linux (latest) |
| Same, on arm64 (Graviton) | Ubuntu 24.04, Debian 13, Amazon Linux 2023, Rocky Linux 9 |
| Python versions tested | 3.6 to 3.14 |
| Outside the CI matrix | Debian 11 and other Linux versions or architectures. |

The CI containers have no systemd, so they prove the installer finds Python and the code runs on each system's own Python. They can't prove the timer starts, or that the instance stops. Only the real Ubuntu test showed that. The full list and results are in [TESTING.md](TESTING.md#-automatic-checks-ci).

<details>
<summary><b>Key terms</b></summary>

| Term | Meaning |
|---|---|
| **EC2 instance** | A computer you rent from AWS. |
| **Stop vs terminate** | *Stop* shuts the instance down and keeps its EBS disks. *Terminate* deletes the instance. This project only requests stops. |
| **EBS** | The instance's disk. It keeps your files while the instance is stopped. |
| **Elastic IP** | A fixed internet address. Optional. |
| **CloudShell** | A terminal inside the AWS console that's already signed in. |
| **CloudFormation stack** | A bundle of AWS pieces created and removed together from one file (`src/ec2-idle-stack.yaml`). |
| **PIN** | The password for your wake page and API. 5 wrong tries lock it for 15 minutes. |
| **SSH** | The usual way to connect to a Linux machine. VS Code and Cursor use it too. |
| **Region** | The AWS location where your instance lives, for example Sydney. |

</details>

---

## 📚 Guides

| | Guide | Read it when |
|---|---|---|
| 🧭 | [SETUP.md](SETUP.md) | You set it up yourself, once. |
| 🤖 | [AGENT_SETUP.md](AGENT_SETUP.md) | An AI assistant sets it up for you. |
| 📖 | [RUNBOOK.md](RUNBOOK.md) | Browser controls, terminal commands, JSON requests, troubleshooting and removal. |
| 🧪 | [TESTING.md](TESTING.md) | You want proof that it works. |
| 🧠 | [WORKFLOW.md](WORKFLOW.md) | You're curious how and why it works. |

<details>
<summary><b>Files in <code>src/</code></b></summary>

| File | Runs on | Purpose |
|---|---|---|
| [ec2-idle-stack.yaml](src/ec2-idle-stack.yaml) | ☁️ AWS CloudFormation | Wake page, permissions, email, optional schedule and optional backup alarm |
| [discover.sh](src/discover.sh) | ☁️ AWS CloudShell | Read-only check of the 5 things that can block setup (including stop protection, Auto Scaling groups, Kubernetes nodes and local disks) |
| [install_guest.sh](src/install_guest.sh) | 🖥️ Your EC2 instance | One-time install, or uninstall, of the idle timer. Installs missing prerequisites. |
| [temp_ssh.sh](src/temp_ssh.sh) | 💻 Your own computer | Opens, and closes, a temporary SSH rule for your IP only, when you need a shell |
| [ec2_idle.py](src/ec2_idle.py), [ec2-idle.service](src/ec2-idle.service), [ec2-idle.timer](src/ec2-idle.timer), [ec2-idle.conf](src/ec2-idle.conf) | 🖥️ Your EC2 instance | Idle timer program and settings |
| [wake_ec2.py](src/wake_ec2.py) | ☁️ AWS Lambda | Wake page and JSON API (built into the stack file) |
| [ec2_up.py](src/ec2_up.py) | 💻 Your computer, optional | Your normal `ssh` waits while a stopped instance wakes, then connects |
| [test_workflow.py](src/test_workflow.py), [check_docs.py](src/check_docs.py), [sync_template.py](src/sync_template.py) | 🧪 Anywhere | Tests, a check that the docs match the code, and maintenance |

</details>

---

<p align="center"><code>stop when idle · wake from anywhere · pay for what you use</code></p>
