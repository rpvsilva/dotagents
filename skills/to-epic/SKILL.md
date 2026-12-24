---
name: to-epic
description: Turn meeting notes, docs or any other source into an epic and its issues on the tracker, after one human approval of the draft.
disable-model-invocation: true
---

Turn source material into an **epic** and its **issues** on the tracker. Issues describe **outcomes**: what the user gets and why, with acceptance criteria and scope. The how (files, code, slicing into tasks) belongs to whoever builds the epic, such as [build-epic](../build-epic/SKILL.md)'s planner.

Input: any mix of pasted text, file paths and links (docs, Notion, Google Docs, ...). Optional: `--budget <usd>`, what the run may spend ([Budget](../_shared/conventions.md#budget)).

## Run folder

`~/.agents/runs/<repo>/to-epic-<slug>/`: `<repo>` is the repo folder's name, `<slug>` a few words naming the epic. It holds `sources/<name>.md` (one note per large source), `prompts/` and `reports/` (each source reader's prompt and output) and `draft.md`.

## Steps

1. **Set up.** [Learn the rules](../_shared/conventions.md#learn-the-rules) with notes file `.agents/to-epic-notes.md` and the `tracker`, `labels` and `issue_template` Settings, falling back to the repo's issue templates (`.github/ISSUE_TEMPLATE/`) and existing labels. Create the run folder, or reuse it. With a budget given or set, or a `budget.json` already in the run folder, call `python3 -I ../_shared/budget.py start <run> --skill to-epic [--budget <usd>]` ([Budget](../_shared/conventions.md#budget)): on exit 4, give the human the line and end. Done when you can name the tracker, the identity and the labels (or know there are none).

2. **Read the sources.** Read short text (under about 100 lines: a pasted paragraph, a page of notes) yourself. For each longer source, and each link, start a `source-reader` subagent with [reader-brief.md](reader-brief.md) as in [Subagents](../_shared/conventions.md#subagents), and run them in parallel. A source with a note in `<run>/sources/` is already read: skip it. Run `budget.py check <run>` before each reader (with no budget, skip it); on exit 4 start none, close the run (`budget.py close <run> budget`), give the report and stop at once, before step 3's tracker search. On exit 3 start none: read each unread source under about 100 lines yourself, writing a short note for it in `<run>/sources/` so a resume does not read it again, and the draft names the rest as unread. Check again as each reader returns. Its role is `reader` ([Protocol](../_shared/conventions.md#protocol)): write its prompt with `python3 -I ../_shared/protocol/prompt.py reader source=<path or link> note=<run>/sources/<name>.md output=<run>/reports/<name>.json --out <run>/prompts/<name>.md` and hand it that file. Check its final message with `python3 -I ../_shared/protocol/check.py reader output <run>/reports/<name>.json --message -` (the message on stdin) and act on the line as Protocol says; on `OK reader blocked`, read that source yourself, or name it as unread in step 5. Done when every source is read, has a note, or (after the warning) is named as unread.

3. **Check the tracker** for open issues that already cover part of the material (search by the key terms of each need). Done when each need is matched to an existing issue or marked new.

4. **Draft `draft.md`**. When `budget.py check <run>` says spent (exit 4), close the run (`budget.py close <run> budget`) and stop here, before drafting or creating any issue:
   - **Epic**: title, `Goal`, `Why`, `Scope`, `Out of scope`.
   - **Issues**, each an outcome a user would notice: title, what and why, `Acceptance criteria` (checkboxes), `Blocked by` (other issues in the draft), `Source` (the passage it came from: file and section, link, or a short quote). No file paths, code or implementation steps. An existing issue from step 3 appears as `reuse #<n>` with one line on why it fits.
   - **Open questions**: each with the answer you assumed in the draft.

   Done when every need from the sources lands in an issue, in `Out of scope`, or in an open question.

5. **Approve.** Show the human: the epic's goal, each issue (title, blocked by, reused or new), the open questions with your assumed answers, and the path to `draft.md`. With more than about 10 issues, propose splitting into several epics. Wait for the answer; on a change, update `draft.md` (removing its `Approved:` line) and show it again. Once the human approves, write `Approved: <date>` as the first line of `draft.md`. Any later edit to the draft removes that line. Done when the human approves.

6. **Create.** Never create from a `draft.md` that lacks the `Approved: <date>` first line. Then run `budget.py check <run>` (with no budget, skip it): on exit 4, close the run (`budget.py close <run> budget`) and end, keeping the approved `draft.md`. Then create with the identity from step 1, under the [Setting's byline](../_shared/conventions.md#byline), in blocker order so each issue can name real numbers:
   1. The epic as a parent issue.
   2. Each new issue, with `Blocked by #<n>` in its body and the labels from step 1. Write the body from the draft; keep the `Source` line.
   3. Link every issue (new and reused) as a sub-issue of the epic; on GitHub, `gh api -X POST repos/<owner>/<repo>/issues/<epic>/sub_issues -F sub_issue_id=<issue id>` (the `id`, not the number). Add native blocking links where the tracker has them (on GitHub, `gh api -X POST repos/<owner>/<repo>/issues/<n>/dependencies/blocked_by -F issue_id=<blocker id>`); when that call fails, the body's `Blocked by` line stands alone.

   Done when the epic lists every issue as a sub-issue.

## Resume

A rerun on the same run folder, with a higher budget or none given, reads only the sources with no note in `<run>/sources/`. It creates no issue twice: step 3's search finds those already on the tracker, and they appear as `reuse #<n>`. A `draft.md` whose first line is `Approved: <date>` is not drafted again, and with it the run reads no more sources: the issues are what the human approved. To add a source, the human asks for it, and the draft is approved again. The run goes on from the draft, but first runs step 3's search again and marks each issue already on the tracker `reuse #<n>`, then goes to step 6. A draft without that line is shown to the human again (step 5) and waits for approval. Never create an issue from a draft without that line. A run with all its work finished closes with `budget.py close <run> done`.

## Report

`budget.py show <run>` as printed (nothing with no budget), the epic's link, one line per issue (number, title, new or reused, blocked by), and the next step: `/build-epic <epic link>`.
