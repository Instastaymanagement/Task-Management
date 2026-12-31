# Task Management

Every **5 minutes**, this workflow reads new Slack messages and guest conversations, finds the tasks in them, and adds them to monday.com assigned to the right person.

1. **Read:** picks up everything new since the last run:
   - **Slack:** new messages and thread replies in every channel the bot has been invited to.
   - **Quo:** new text messages on the London (Canada) and Boston (USA) Quo numbers. Calls aren't read, and the "Primary" number isn't linked. Tasks from the London number are marked Canada, tasks from the Boston number USA (set in `QUO_NUMBERS` in the workflow).
   - **Hospitable:** new messages in every guest conversation (reservations from 6 months ago to a year ahead). Templated automated messages are left out, and so are host replies that only say thanks or "I'll get back to you" (see below).
2. **Find:** Claude reads the conversation and picks out real tasks (things someone was asked to do, agreed to do, or clearly needs to do). It skips chit-chat, FYIs, work that's already done, and tasks already open on the boards. For each task it decides:
   - **who** should do it (whoever was asked, @-tagged, or said "I'll do it"), following the rules in [Who does what](#who-does-what),
   - **USA or Canada**, from the property, city, or channel (it's given both Properties Master lists). Guest conversations always go to the country of the reservation's property.
   - a **deadline**, if one was mentioned ("by Friday", "tomorrow").
3. **Add:** creates the task on the **Task Hub** board (Instastay Automated → 📋 Task Hub, `18436688444`), which holds the tasks of both countries. Its **Country** column says which one a task is for (USA, Canada, or Both for the shared Daily Checklist), and its 🇺🇸 USA / 🇨🇦 Canada views filter on it.

Each new item goes in the **Active task** group (Maintenance tasks go in **Property Maintenance**, as subitems of their property's row, see below, and Claims tasks, warranty claims included, in **Claims**, so each kind is listed in one place) with:

- **Name:** a short description of the task.
- **Country:** USA or Canada.
- **Category:** one of Maintenance, Cleaning, Guest, Claims, Payments & Bills, Owners, Listings & Licensing, Admin & Hiring, picked by Claude.
- **Person:** the assignee. monday notifies them.
- **Status:** Not done.
- **Property Link:** the property the task is about, linked to its row in that country's Properties Master (the column connects to both). Guest tasks link through the property's Hospitable ID; for Slack and Quo, Claude picks the property from the Properties Master list.
- **Deadline:** always set. A date given in the conversation is used as is. Otherwise Claude sets one from urgency: today for problems affecting a staying guest or safety; the day before the next check-in for turnover work; 1–2 days for replies, laundry, deliveries and payments; 3–7 days for routine maintenance and purchases; up to 2 weeks for admin and licensing.
- **Notes/Updates:** the details, where it came from (a link to the Slack message, or the guest, property and reservation code), and a `[slack …]` or `[hospitable …]` key. The key stops the same message from ever creating a second item.

### Property Maintenance: one row per property

In **Property Maintenance** each row is a property (named after it, linked to its Properties Master row, with its Country), and the maintenance tasks for that property are the row's **subitems**. A new Maintenance task goes under its property's row; the row is created the first time a property gets a task. Tasks not tied to a property go under **No property (USA)** or **No property (Canada)**.

Each subitem has the task's Person, Status, Deadline and Notes/Updates (with the source key), and Claude updates and closes subitems the same way as other tasks, with a comment on the subitem. The row keeps up with its open subitems: its Deadline is the earliest open deadline, its Person everyone assigned to an open subitem, and its Status Working on it once any subitem is in progress. When every subitem is Done the row is marked Done, moves to **Completed task**, and is archived that night with its subitems. A task for that property after that starts a new row.

### Early check-in and late checkout requests

A request for an early check-in or a late checkout only shows up the day before that check-in or checkout. Until then it waits in the **Upcoming Check-in/out Requests** group at the bottom of the Task Hub, with its deadline set to the day before. Claude reads the check-in or checkout date from the conversation.

Every run (every 5 minutes) moves the requests whose day has come into **Overdue & Due Today**, so they appear just after midnight Toronto time on the day before. A request for tomorrow or today goes straight on the board. Claude can still close or update a waiting request, but only once the guest has a definite yes or no (or withdrew the request). A reply that puts it off, like "please check back the day before", leaves the task open.

### Tasks for the same property stay together

In every open group, tasks for the same property sit next to each other. A new task goes right after the group's other tasks for its property, and each run moves back any that got split up, for example by the automation that moves tasks to Overdue & Due Today. Tasks with no property, and the Completed task, Daily Checklist and Weekly Tasks groups, are left where they are.

### Renaming groups

Groups can be renamed freely: the workflows find them by their monday group id, which doesn't change. The ids are set at the top of `slack_tasks.py` (`TASK_GROUP`, `DONE_GROUP`, `CATEGORY_GROUPS`, …). If the group for new tasks (`TASK_GROUP`, now **Active task**) is deleted, the run stops with an error instead of dropping tasks into the Daily Checklist.

### Who does what

Claude puts each task in a work area, and the task goes to that area's person, whoever was asked:

| Work | Person |
|---|---|
| Customer service: guest replies and requests, reviews, guest refunds, damage claims against guests | Rommel |
| Maintenance (warranty claims included), cleaning and turnovers, listings and listing optimization | Ian |
| Purchases, receipts, expenses, invoices, bills, paying cleaners, contractors, vendors and owners | Alex |
| Everything else (owner communication, hiring, admin) | Whoever was asked. Owner tasks nobody was asked to do go to Rommel. |

To change this, edit `AREA_OWNERS` and `CATEGORY_FALLBACK` in `slack_tasks.py`. People are matched to monday users by first name, as it's written in monday (Alex is `Alexsies`).

**When someone leaves:** add their first name to `FORMER_STAFF`, and give their areas to someone else. They never get a task again, even if their monday account is still active. Days off aren't covered automatically.

### Closing and updating tasks

Each run also checks the open one-off tasks (every group except Daily Checklist and Weekly Tasks) against the new messages. Claude only acts on what the new messages show:

- **Done:** the work was finished, the question was answered, or the task was cancelled. Example: a host reply in Hospitable that gives the guest the parking rules closes "Reply to Heather about parking". The status is set to **Done** and the item moves to **Completed task**.
- **In progress:** someone took it on but hasn't finished. The status is set to **Working on it**.
- **Note:** new details, a blocker or a changed plan, with no status change.

If the conversation sets a new date, the deadline is moved. Every change leaves a short comment on the item, written the way a teammate would post it, saying what happened and who did it. It's posted as the person whose monday API token the automation uses. The Daily Checklist and Weekly Tasks groups are never touched, since they repeat.

From guest conversations, Claude picks out work the team has to do for the stay: repairs, missing items, supplies, cleaning, laundry, early check-in or late checkout to arrange, refunds or charges, complaints to follow up, and anything a host reply promised. Questions the host already fully answered (wifi, parking, directions) are skipped.

If a task can't be tied to a country, it's marked Canada. Change `DEFAULT_COUNTRY` in the workflow to change this.

### Messages that don't need Claude

Host replies in Hospitable and outgoing Quo texts made only of thanks, greetings and "I'll get back to you" lines (e.g. "Thanks for asking. I've received your message and will get back to you.") are shown to Claude as earlier conversation, not as new messages. If they're the only new messages, the run skips the Claude call. A reply with anything else in it, such as dates, a decision or a promise of specific work, is read as normal. Guest messages are always read.

### Purchase requests from the General Form

Every run also copies cleaners' purchase and supply requests from **Field Team Submissions (General Form)** (Canada `18435476614`, USA `18435502755`) to the **Purchase Requests** board (Instastay → 📋 Task Hub, `18439221614`), at the top of **New Requests**, so the group runs newest to oldest. `purchase_requests.py` does this, with no Claude call. A submission counts as a request when it has any of:

| In the form | Request Type |
|---|---|
| **Purchase Made?** = Yes | Purchase made (the cleaner bought something and needs to be paid back) |
| Form Type **Urgent Maintenance / Supplies Requests** | Urgent request |
| **Supplies Needed?** with anything other than NO RESTOCK NEEDED, or **Beddings Needed?** with anything other than No / None / N/A | Supplies needed |

**One list per property:** a submission for a property that already has an open request in **New Requests** is added to that request instead of making a new one. Its items are added as subitems (an item that's already on the list and not Done isn't added twice), its cleaner is added to Requested By, the Date becomes the latest, notes are appended, and the request moves back to the top. Supply and urgent requests share one list; purchases (paid back to the cleaner) get their own, with the amounts added up. Once a request is moved out of New Requests, the next submission for that property starts a new one.

Each request is named after its property only ("Other property (name)" when the form says Others). The items are listed only as **subitems**, one per supply, bedding item or thing bought, each with its own Status (Needed / Ordered / Done / Not needed) and the Date it was asked for, so they can be ticked off one by one. The request also has who asked, the country, the date, the property link, the amount for purchases, the priority, a **Notes** column with receipts and the cleaner's notes, and a link to the form submission. Its Status starts at **New**; set it to Ordered, Done, Reimbursed or Not needed. The **Form Item ID** column stops a submission from being copied twice. Don't delete requests you don't need, mark them **Not needed**: a deleted request from the last 7 days (`PURCHASE_LOOKBACK_DAYS`) would be added again. Submissions whose name starts with "TEST" are skipped, and so is work dated before November 1, 2026 (`PURCHASE_SINCE`).

### Nightly archive

Every night from 10 pm to midnight Toronto time, the task scan (`.github/workflows/slack-tasks.yml`) moves finished tasks from the Task Hub to **Task Hub · Archive** (`18436688447`), into its Completed task group. That's everything in Completed task, plus anything marked Done in another one-off group. Daily Checklist and Weekly Tasks items are never moved. Comments, files, the Country and the property link come along. GitHub's own nightly timer (`.github/workflows/archive-tasks.yml`) is a backup; it often starts hours late, so it still acts until 9 am Toronto time. To preview, run *Archive finished tasks* manually with **dry_run** ticked.

## Setup

### 1. Slack app

1. Go to <https://api.slack.com/apps> → **Create New App** → *From scratch* and pick the Instastay workspace. Keep it as an internal app for your own workspace (Marketplace-distributed apps get much tighter message-reading limits).
2. **OAuth & Permissions** → *Bot Token Scopes*, add:
   `channels:history`, `channels:read`, `groups:history`, `groups:read`, `users:read`, `users:read.email`
3. **Install to Workspace** and copy the **Bot User OAuth Token** (`xoxb-...`).
4. In each channel to watch, type `/invite @<app name>`. The bot only reads channels it's in.

`users:read.email` lets the script match Slack people to monday users by email. That way Claude knows that the Slack name "Falis Ahmed" and the monday user "Falis" are the same person.

### 2. Repository secrets

Add these in **Settings → Secrets and variables → Actions**:

| Secret | Notes |
|---|---|
| `SLACK_BOT_TOKEN` | Bot token from step 1 |
| `MONDAY_API_TOKEN` | monday.com → avatar → Developers → My access tokens |
| `HOSPITABLE_API_TOKEN` | Hospitable → Apps → API access → personal access token (read access is enough). Without it, guest conversations are skipped. |
| `QUO_API_KEY` | Quo → Settings → API → generate key. Without it, Quo texts are skipped. |
| `ANTHROPIC_API_KEY` | Claude API key from console.anthropic.com |
| `ANTHROPIC_WORKSPACE_ID` | Only needed if the API key isn't scoped to a workspace |

You can reuse the monday, Hospitable and Anthropic values from the Review-Automation / Review-Response repos.

## Running

- **Scheduled:** every 5 minutes, and **creates tasks for real**. GitHub sometimes starts scheduled runs a few minutes late. Nothing is missed when that happens, because each run reads everything since the last successful run.
- **Manually:** Actions → *Slack tasks to monday.com* → Run workflow. **dry_run** is ticked by default. It lists the tasks it would create on the run page without touching monday or moving the checkpoint.
- **First run:** reads the last 2 hours (`FIRST_RUN_HOURS`).
- **Only some channels:** set `SLACK_CHANNELS` in `.github/workflows/slack-tasks.yml`, e.g. `"maintenance,cleaning-ops,team"`.

### Exact 5-minute runs (external cron)

GitHub's own timer often runs late or skips runs. A free cron service starts the workflow every 5 minutes through GitHub's API. The GitHub timer stays on as a backup. If two runs overlap, the second waits for the first, and a Slack message never creates more than one task.

1. **GitHub token:** GitHub → avatar → Settings → Developer settings → Personal access tokens → **Fine-grained tokens** → Generate new token.
   - Resource owner: **Instastaymanagement**
   - Repository access: **Only select repositories** → Task-Management
   - Permissions → Repository → **Actions: Read and write** (nothing else)
   - Expiration: up to 1 year. Put a reminder in your calendar to renew it.
2. **cron-job.org:** sign up for free, then **Create cronjob**:
   - URL: `https://api.github.com/repos/Instastaymanagement/Task-Management/actions/workflows/slack-tasks.yml/dispatches`
   - Schedule: every 5 minutes
   - Advanced → Request method: **POST**
   - Advanced → Headers:
     - `Authorization: Bearer <your token>`
     - `Accept: application/vnd.github+json`
     - `Content-Type: application/json`
     - `X-GitHub-Api-Version: 2022-11-28`
   - Advanced → Request body: `{"ref":"main","inputs":{"dry_run":"false"}}`
3. Click **Test run**. A good response is **204 No Content**, and a new run appears under Actions within a few seconds.

Leave `"dry_run":"false"` in the request body. Without it, manual runs default to a dry run and create nothing.

The time of the last run is stored in the GitHub Actions cache (`slack-state-*`), separately for Slack and Hospitable. If Hospitable is down, guest conversations are retried on the next run, and Slack carries on. If the cache is cleared, the next run reads the last `FIRST_RUN_HOURS` again. The Slack key in each item's notes stops anything already added from being added twice.

## Tests

```
pip install -r requirements.txt
python -m unittest discover -s tests
```
