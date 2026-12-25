---
name: going-to-sleep
description: Use when the user is going to rest or sleep and leaves a last round of work (睡前最後一輪, 我要睡了, 準備休息, 做完就讓電腦睡), says only that the Mac may sleep (電腦可能會休眠), or says they are up again (我起床了, 我醒了, 早安).
---

# Going to sleep

Finish the last round while the user is away.
Entering this round authorizes sleep unless the user says to keep the Mac awake (不要休眠, 電腦不要睡).
Sleep itself is safe for running work.
When the user only says the Mac may sleep, tell the other sessions just that monitors and loops may not survive and must be recreated after wake, without asking for extra commits, pushes or pauses of long runs, and skip the steps below.

1. **Record the mandate** in the daily memory log: the work to finish, what may be merged or pushed, whether and when the Mac may sleep, and who owns sleep.
   During the round, sessions may deploy, publish releases, investigate read-only, and make design judgments directly supported by the user's stated principles, all within the scope of their assigned work and subject to specific user restrictions and project gates.
   Leave decisions outside the mandate for morning.
   Name one sleep owner: the session the user named, or the session handling the sleep instruction if none was named.
2. **Collect the open questions first**: hand `/boss auto alert <his words>` through `robot_hand` (kind `pi`) in the collecting main's pane. Straw Boss asks every main for its plan, stop time and questions, wakes this session once with the state, and `boss_wait_ask` without ids opens the decision sheet for the user; it delivers each answer to its asker. Every main's plan carries its sleep blockers and safe stopping time.
   When the user is already leaving, skip the round and go to step 3.
   Leave commands that can open a password, keychain, certificate, or Touch ID dialog for morning (`rules/system-dialogs.md`).
   When Straw Boss is not running, tell the sessions the mandate, its limits and the sleep owner yourself, once each through `intercom`.
3. **Turn on auto mode** after the sheet, while the user is still here: hand `/boss auto on <his words>` through `robot_hand` (kind `pi`) as the last thing the user answers, or have them tell the head tower 「我要睡了」. A time in the words becomes the target, and the notice tells every main. Straw Boss then refuses every new wait, parks the tower cards, and decides new questions by its night rule. When the user declines or Straw Boss is not running, log it and go on.
4. **Make sure a wait watchdog runs, then arm the runbook watches.** The session that handles the sleep instruction owns the watchdog: confirm one is running (`LoopList` here, or a watchdog loop id another session logged in today's daily log for this sleep), else arm it with `LoopCreate`, and log its id in the daily log. The watchdog recurs about every 15 minutes; it answers a session waiting on a question or a tower card from the mandate and that session's own recommendation, nudges an idle main with work left only when the mandate gives work (idle means its Herdr pane state is idle and nothing of its runs, no monitor or subagent; board idle time alone is not a signal, and a session whose pane is working is never asked), and checks output (new merge requests, commits, landed trains) beyond pane activity. Then arm every watch the projects' runbooks name for unattended work (for moldplan-center's agent tower: the train handoff and output watches in `docs/runbooks/agent-tower.md`) and log their ids.
   A session without `LoopCreate` (a tower, for one) that receives a sleep instruction says so in its reply and hands the arming to a main session that has the tools, naming the mandate, and confirms the arming in the daily log.
5. **Set a safety deadline** if sleep is allowed: the sleep owner arms a one-shot `LoopCreate` (about two hours by default) to push verified work covered by the mandate and follow steps 7–8.
   If the user says to finish specified work before sleeping, schedule a status check instead; keep working until that work is done.
6. **Finish the round without the user** through the `anchorloop` autonomous-run playbook, with no `ask_user_question`, `robot_hand`, or `secret_drop`. A new question goes to `cli.mjs auto ask`, whose answer says whether to go on or wait for morning. Work that still cannot be verified stays on its local branch and goes into the daily log. Push only what the mandate covers; work the deadline cuts short ends through the `pause` playbook.
7. **Check for an open system dialog**: run `pgrep -lx SecurityAgent`. A running `SecurityAgent` means a password, keychain, or certificate dialog holds the keyboard. If the Mac sleeps with it open, the keyboard and Finder stop working after wake, and only a forced shutdown recovers them (2026-11-13). When it runs, the Mac stays awake: find the session that ran the command (its last commands near the dialog's start in `log show --predicate 'process == "WindowServer" AND eventMessage CONTAINS "SecurityAgent"' --last 12h`), stop that command, and put the dialog first on the morning list. Leave the Mac awake, with its screen locked, until the user answers the dialog.
8. **Sleep**: the sleep owner alone decides when to sleep, within the user's timing instructions and after checking reported blockers.
   Broadcast that the Mac is going to sleep, wait up to five minutes for a session that must stop something first, delete the deadline loop, stop any `caffeinate` you started, run the step 7 check again, then run `pmset sleepnow`.

**Complete when:** finish-first work is done, any other unfinished work is logged, and the Mac is asleep or kept awake as required by the mandate or step 7.

## Waking up

1. **If auto mode is on**, tell the user to type `/boss auto off` themselves; it wakes the other mains and prints the return list (parked waits, what was refused, what towers and the night rule decided). Add that list to the morning list.
2. **Recheck what the sleep paused** (`MonitorList`, `LoopList`): recreate every watch step 4 logged that is gone and still needed, and resume interrupted work through the `anchorloop` pickup playbook.
3. **Present the morning list** from the daily log: what landed, what is left over, and what needs the user. List any system dialog found at step 7 first.
4. **Hand over cleanup** the tools refused (worktrees, panes, processes) as one command through `robot_hand`, after confirming each target is pushed or no longer needed.
