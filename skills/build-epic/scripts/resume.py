#!/usr/bin/env python3
"""Resumes a run folder that already exists: SKILL.md's resume rules in one call.

Usage: python3 -I resume.py <run> [--budget <usd>]

A run with a budget record (`budget.json`), a `--budget` flag or the `budget_usd` Setting first runs
`../_shared/budget.py start <run> --skill build-epic`. When that says the run is still stopped (the same or a lower
budget), resume prints `OK run stopped <the Budget line>` and changes nothing else. Otherwise it clears each task's
`Held:` line and settles the tasks as below, except that a task that was `Held: budget` and holds work (a `Finished:`
line, uncommitted changes in its worktree, commits its ticket branch lacks) keeps its worktree and branch: with a
`Finished:` line it goes on to its merge, with a fresh report to `finish`, and with neither it is named in the OK line's
`reissue=<ids>` for the orchestrator to start again in the same worktree, and keeps `Held: reissue` until `task_prompt.py` writes its new prompt, which
clears it and writes `Kept: yes` (a rerun of resume still sees the task holds work until it is finished). A held task with no work goes back to `ready`.
An explorer whose prompt is written and whose note and output are missing never reported: its prompt is deleted, so
`next.py` asks for it again.

- An `in-review` ticket whose PR merged becomes `merged`.
- An `in-progress` task whose branch head is on the local ticket branch (`merge_task.py` merged it, then stopped)
  becomes `done`, with the merge commit as its `Commit:` line, its worktree and branch removed.
- Any other `in-progress` task with a `Finished:` line (`finish_task.py` committed its work), or a report not older
  than its task file, is left as it is, for the orchestrator to take to Merge (or `finish`).
- An `in-progress` task with neither goes back to `ready`, its worktree and branch removed: its implementer had not
  reported.

Prints `OK run resumed <n> actions`, `n` counting each status set; a rerun prints `0 actions`. Fails `pr-view` when a
ticket PR's state cannot be read.
"""
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from steplib import budget, ci, core, gitops, merge, runfolder  # noqa: E402
from start_task import names, slug  # noqa: E402


class Resume:
    def __init__(self, ctx):
        self.ctx, self.run = ctx, ctx.run_dir
        self.actions = 0
        self._info = None

    @property
    def info(self):
        if self._info is None:
            self._info = runfolder.run_info(self.run)
            self._info["Repo"] = core.resolve(self._info["Repo"])
        return self._info

    def git(self):
        return gitops.Git(self.info["Repo"], self.ctx.log)

    def merged(self, pr):
        return merge.view(pr, self.ctx.log, self.info["Repo"]).get("state") == "MERGED"

    def set_status(self, path, status):
        self.ctx.note(f"{path.name}: {runfolder.get(path, 'Status')} -> {status}")
        runfolder.set_header(path, "Status", status)
        self.actions += 1

    def tickets(self):
        for path in sorted((self.run / "tickets").glob("*.md")):
            pr = ci.pr_number(runfolder.get(path, "PR"))
            if runfolder.get(path, "Status") == "in-review" and pr and self.merged(pr):
                self.set_status(path, "merged")

    def drop_worktree(self, task):
        """Removes the task's worktree and its `task/<ticket-slug>/<NN>` branch, either already gone being fine."""
        tt, nn = names(task)
        ticket = runfolder.ticket_file(self.run, tt)
        git = self.git()
        git.worktree_remove(self.run / "worktrees" / f"{tt}-{nn}")
        branch = runfolder.get(ticket, "Branch")
        if branch:
            git.branch_delete(f"task/{slug(branch)}/{nn}")
        return ticket

    def landed(self, path):
        """The merge commit that landed the task's branch head on the local ticket branch, or None."""
        tt, nn = names(path)
        branch = runfolder.get(runfolder.ticket_file(self.run, tt), "Branch")
        git = self.git()
        task_ref, ticket_ref = f"refs/heads/task/{slug(branch or '')}/{nn}", f"refs/heads/{branch}"
        for ref in (task_ref, ticket_ref):
            if not branch or git._git("rev-parse", "--verify", "--quiet", ref, check=False).rc != 0:
                return None
        head = git.tip(task_ref)
        if not git.is_ancestor(head, ticket_ref):
            return None
        out = git._git("rev-list", "--first-parent", "--merges", "--parents", ticket_ref).out
        return next((line.split()[0] for line in out.splitlines() if head in line.split()[2:]), None)

    def held(self, path):
        return (runfolder.get(path, "Held") or "").strip().lower() not in ("", "none")

    def kept(self, path):
        """`Kept: yes`: `task_prompt.py` cleared a `Held:` mark on a task holding work, so its implementer may still be
        working in the worktree: the work stays known until the task is finished."""
        return (runfolder.get(path, "Kept") or "").strip().lower() == "yes"

    def tasks(self):
        """Settles the in-progress tasks; returns the ids to start again (held with work, no report, no `Finished:`)."""
        again = []
        for path in sorted((self.run / "tasks").glob("*.md")):
            if runfolder.get(path, "Status") != "in-progress":
                continue
            held = self.held(path) or self.kept(path)
            ident = path.stem.split("-", 2)
            ident = f"{ident[0]}-{ident[1]}"
            commit = self.landed(path)
            if commit:
                self.drop_worktree(path)
                runfolder.set_header(path, "Commit", commit)
                self.set_status(path, "done")
            elif held and budget.task_has_work(self.run, ident):
                if not runfolder.get(path, "Finished") and not self.reported(path, ident):
                    again.append(ident)
            elif not runfolder.get(path, "Finished") and not self.reported(path, ident):
                self.drop_worktree(path)
                if self.kept(path):
                    runfolder.set_header(path, "Kept", "none")
                self.set_status(path, "ready")
        return again

    def reported(self, path, ident):
        report = self.run / "reports" / f"{ident}.json"
        return report.is_file() and report.stat().st_mtime_ns >= path.stat().st_mtime_ns

    def clear_held(self, again):
        """Clears each `Held:` line (`none`, as `task_prompt.py` does), except a task to start again keeps `reissue`:
        a rerun of resume still sees it holds work, and `task_prompt.py` clears the mark with the prompt it writes."""
        for path in sorted((self.run / "tasks").glob("*.md")):
            if self.held(path) or (self.kept(path) and "-".join(path.stem.split("-", 2)[:2]) in again):
                ident = "-".join(path.stem.split("-", 2)[:2])
                runfolder.set_header(path, "Held", "reissue" if ident in again else "none")

    def explorers(self):
        """Deletes the prompt of each explorer that never reported, so `next.py` asks for it again."""
        for prompt in sorted((self.run / "prompts").glob("explore-*.md")):
            area = prompt.stem[len("explore-"):]
            if not (self.run / "notes" / f"{area}.md").is_file() and not (self.run / "reports" / f"{prompt.stem}.json").is_file():
                self.ctx.note(f"{prompt.name}: explorer never reported, asked for again")
                prompt.unlink()
                self.actions += 1


def parse(args):
    flag = None
    args = list(args)
    while args:
        word = args.pop(0)
        if word == "--budget" and args and flag is None and args[0].strip():
            flag = args.pop(0).strip()
        else:
            raise core.Fail("usage: resume.py <run> [--budget <usd>]")
    return flag


def start_budget(ctx, flag):
    """`budget.py start` when the run has a record, a flag or a Setting. Returns the line to print when the run is
    still stopped, else None."""
    run = ctx.run_dir
    wanted = budget.wanted(run)
    if wanted and wanted[0] == "fail":
        raise core.Fail(f"budget: {wanted[1]}")
    if flag is None and wanted is None and budget.load(run) is None:
        return None
    cmd = [sys.executable, "-I", str(budget.SHARED), "start", str(run), "--skill", "build-epic"]
    if flag is not None:
        cmd += ["--budget", flag]
    proc = subprocess.run(cmd, capture_output=True, text=True, stdin=subprocess.DEVNULL, cwd=budget.repo_dir(run))
    ctx.note(f"budget start: rc={proc.returncode} {proc.stdout.strip()} {proc.stderr.strip()}")
    line = " ".join((proc.stdout.strip().splitlines() or [""])[-1].split())
    if proc.returncode == 4:
        return line
    if proc.returncode != 0:
        raise core.Fail("budget: " + " ".join((proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}").split()))
    return None


def step(ctx):
    flag = parse(ctx.args)
    stopped = start_budget(ctx, flag)
    if stopped:
        return "stopped", stopped
    r = Resume(ctx)
    r.explorers()
    r.tickets()
    again = r.tasks()
    r.clear_held(again)
    return "resumed", f"{r.actions} actions" + (f" reissue={','.join(again)}" if again else "")


if __name__ == "__main__":
    if len(sys.argv) > 1 and not core.resolve(sys.argv[1]).is_dir():
        print(f"FAIL run no-run-folder: {core.resolve(sys.argv[1])}")  # core.main would create it for its log
        sys.exit(1)
    core.main("resume", step, takes_id=False)
