#!/usr/bin/env python3
"""The budget record of a skill run: the only writer of `<run>/budget.json` and of the session's pointer.

    budget.py start [<run>] --skill <skill> [--name <name>] [--tool <tool>] [--budget <usd>]
    budget.py check <run>
    budget.py close <run> budget|done
    budget.py show <run>

start resolves the budget (`--budget`, else the `budget_usd` Setting for the skill in this repo), writes the record and
the session's pointer, and prints one line. With no budget it writes nothing and prints `OK budget off`.
check measures the run through `../telemetry/spend.py` (called by path, never imported, so core works without it),
updates the record and prints one line: `OK budget <phase> spent=$<x> of $<y> (<z>%)`.

The record is `skill-budget/v1` (skills/telemetry/fixtures/budget.json holds one). A stretch is one session's part of
the run: it starts at the skill's invocation in that session, or at the session's start when the log shows none.
The pointer `<common git dir>/skill-runs/<session id>.json` lists the run folders of that session, newest last.

check also decides the phase: `open` below the warning point, `winding` at or over it (exit 3; the first such call
prints the one warning line for the human), `spent` at or over the budget (exit 4; one line), and `stopped` (exit 4)
once `close <run> budget` ended the run. A spend that can't be read never moves the phase. close measures a last
time and ends the run (`budget` records the stop, `done` the finished work); twice changes nothing. show prints the
report block and measures nothing. start on a run with a record resumes it (see `start`).
With no <run>, start uses `~/.agents/runs/<repo>/<skill>-<name>/`, or the newest stopped run of the skill and tool that
spent less than the budget and that the budget is over, and prints `run=<folder>`. A start inside another skill's live budgeted run prints
`OK budget inner of=<skill>` and writes nothing. A record holds one tool: start or check from another exits 2.

Exit: 0 may start (also when nothing is measured), 1 the Setting or the measuring failed, 2 a bad argument, 3 winding
down, 4 spent or stopped.
Python 3.9 stdlib only; it never reads a settings file itself.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no lock, as nothing else there locks either
    fcntl = None

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEND = HERE.parent / "telemetry" / "spend.py"
SCHEMA = "skill-budget/v1"
TOOLS = ("claude", "codex", "pi", "opencode", "cursor")
# The variable each tool's session sets; the first set one names the tool.
SESSION_VARS = (("claude", "CLAUDE_CODE_SESSION_ID"), ("claude", "CLAUDECODE"), ("pi", "PI_SESSION_FILE"),
                ("opencode", "OPENCODE_SESSION_ID"), ("codex", "CODEX_THREAD_ID"))
# The variable that tells two sessions of one tool apart.
IDENTITY_VAR = {"claude": "CLAUDE_CODE_SESSION_ID", "codex": "CODEX_THREAD_ID", "opencode": "OPENCODE_SESSION_ID",
                "pi": "PI_SESSION_FILE"}


class Stop(Exception):
    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def now():
    stamp = datetime.now(timezone.utc)
    return stamp.strftime("%Y-%m-%dT%H:%M:%S.") + f"{stamp.microsecond // 1000:03d}Z"


def settings_command():
    home = Path.home() / ".agents" / "bin" / "settings"
    if home.exists():
        return [str(home)]
    found = shutil.which("settings")
    if found:
        return [found]
    return ["bash", str(ROOT / "scripts" / "settings.sh")]


def setting(args, cwd):
    """`settings <args>` run in the repo: its stdout, or Stop(1) with its own message."""
    try:
        proc = subprocess.run([*settings_command(), *args], capture_output=True, encoding="utf-8", cwd=cwd,
                              stdin=subprocess.DEVNULL)
    except OSError as error:
        raise Stop(f"budget: cannot run the settings command: {error}", 1)
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip() or f"settings exited {proc.returncode}"
        raise Stop(message, 1)
    return proc.stdout.strip()


def positive(text, what):
    try:
        value = float(text)
    except (TypeError, ValueError):
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise Stop(f"budget: {what} must be a number over 0, got {text!r}", 2)
    return int(value) if value == int(value) else value


def resolve(skill, flag, cwd, record=None):
    """(budget in USD, source) or (None, None): a new --budget, else the one the record took from a flag, else the
    Setting now (unset: no budget)."""
    if flag is not None:
        return positive(flag, "--budget"), "flag"
    if record and record.get("source") == "flag" and record.get("budget_usd"):
        return record["budget_usd"], "flag"
    value = setting(["get", skill, "budget_usd"], cwd)
    if not value:
        return None, None
    if os.environ.get("DOTAGENTS_BUDGET_USD"):
        source = "flag"
    else:
        source = "repo" if setting(["get", skill, "budget_usd", "--repo"], cwd) else "machine"
    return positive(value, "the budget_usd Setting"), source


def session_tool():
    return next((name for name, var in SESSION_VARS if os.environ.get(var)), None)


def tool_of(flag, record):
    """The tool of the run. A record holds one: from another tool, Stop(2) naming the one to resume in."""
    if flag and flag not in TOOLS:
        raise Stop(f"budget: unknown tool {flag!r}; use one of {', '.join(TOOLS)}", 2)
    if record and record.get("tool"):
        here = flag or session_tool()
        if here and here != record["tool"]:
            raise Stop(f"budget: this run is recorded for {record['tool']}; resume it in {record['tool']}", 2)
        return record["tool"]
    tool = flag or session_tool()
    if not tool:
        raise Stop("budget: cannot tell which tool this session runs in; pass --tool "
                   "<claude|codex|pi|opencode|cursor>", 2)
    return tool


def git(cwd, *args):
    try:
        proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL)
    except OSError:
        return None
    out = proc.stdout.strip()
    return out if proc.returncode == 0 and out else None


def repo_of(cwd):
    top = git(cwd, "rev-parse", "--show-toplevel")
    return os.path.realpath(top) if top else None


def common_dir(cwd):
    out = git(cwd, "rev-parse", "--git-common-dir")
    if not out:
        return None
    path = Path(out)
    return path if path.is_absolute() else Path(cwd) / path


class Locked:
    """An exclusive lock on a folder, held while a file in it is read, changed and written."""

    def __init__(self, folder):
        self.folder = folder
        self.fd = None

    def __enter__(self):
        if fcntl is not None:
            self.fd = os.open(self.folder, os.O_RDONLY)
            fcntl.flock(self.fd, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_):
        if self.fd is not None:
            os.close(self.fd)


def read_json(path):
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


def write_json(path, data):
    path = Path(path)
    temp = path.with_name(f".{path.name}.{os.getpid()}")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def point(cwd, session, run):
    """Lists the run in the session's pointer, once, newest last. Nothing outside a git repo; a failure is silent."""
    common = common_dir(cwd)
    if common is None or not session:
        return
    folder = common / "skill-runs"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with Locked(folder):
            path = folder / (re.sub(r"[^A-Za-z0-9._-]", "_", str(session)) + ".json")
            runs = (read_json(path) or {}).get("runs")
            runs = [r for r in runs if r != run] if isinstance(runs, list) else []
            write_json(path, {"runs": runs + [run]})
    except OSError:
        pass


def spend_json(args):
    """spend.py's JSON for these arguments; Stop(1) naming why it could not be read."""
    try:
        proc = subprocess.run([sys.executable, "-I", str(SPEND), *args], capture_output=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL)
    except OSError as error:
        raise Stop(f"cannot run spend.py: {error}", 1)
    if proc.returncode != 0:
        lines = proc.stderr.strip().splitlines()
        raise Stop(lines[-1] if lines else f"spend.py exited {proc.returncode}", 1)
    try:
        found = json.loads(proc.stdout)
    except ValueError:
        raise Stop("spend.py printed no JSON", 1)
    if not isinstance(found, dict):
        raise Stop("spend.py printed no JSON object", 1)
    return found


def session_now(tool, cwd, skill):
    return spend_json(["--session-now", "--tool", tool, "--cwd", str(cwd), "--skill", skill])


def stretch_from(report, stretches, session):
    """Where a new stretch of this session starts: the skill's invocation there, else the session's start; never
    before the end of an earlier stretch of the same session."""
    begun = report.get("skillStart") or report.get("start") or now()
    for old in stretches:
        if old["session"] == session and old.get("to") and old["to"] > begun:
            begun = old["to"]
    return begun


def usd(value):
    return f"{value:.2f}"


def money(value):
    return f"{value:g}"


RANK = {"open": 0, "winding": 1, "spent": 2}
CODE = {"winding": 3, "spent": 4, "stopped": 4}
ENDED = ("stopped", "done")


def phase_for(spent, budget, warn):
    if spent >= budget:
        return "spent"
    return "winding" if spent >= warn * budget else "open"


def share(spent, budget):
    return f"${usd(spent)} of ${usd(budget)} spent ({round(100 * spent / budget)}%)"


def resume_budget(record):
    """A whole-dollar budget over the one the run stopped at, whose warning point is over what is spent."""
    return max(math.floor(record["spent_usd"] / record.get("warn_at", 0.9)), math.floor(record["budget_usd"])) + 1


def warn_line(record):
    return (f"Budget: {share(record['spent_usd'], record['budget_usd'])}. "
            "No new subagent or remote run starts; those running finish.")


def spent_line(record):
    return (f"Budget: {share(record['spent_usd'], record['budget_usd'])}. "
            "The budget is reached: nothing new starts; record what returns and report.")


def resume_over(record):
    """What a budget must be over to resume the run, to the cent: the spend and the budget it stopped at."""
    return math.ceil(max(record["spent_usd"], record.get("budget_usd") or 0) * 100 - 1e-9) / 100


def stopped_line(record):
    over = resume_over(record)
    return (f"Budget: {share(record['spent_usd'], record['budget_usd'])}. This run is stopped; "
            f"resume it with a budget over ${usd(over)}, such as --budget {resume_budget(record)}.")


def reopens(record, budget):
    """Whether this budget reopens the run: over what it spent and over the budget it stopped at."""
    return budget > max(record["spent_usd"], record.get("budget_usd") or 0)


def status_line(record, reason=None):
    spent, budget = record["spent_usd"], record["budget_usd"]
    line = f"OK budget {record['phase']} spent=${usd(spent)} of ${money(budget)} ({round(100 * spent / budget)}%)"
    if reason:
        line += f" stale: {reason}"
    elif record.get("estimated"):
        line += " estimate: " + ", ".join(str(u["what"]) for u in record["unpriced"])
    return line


def repo_folder(cwd):
    """The main checkout's folder name, also from a linked worktree."""
    common = common_dir(cwd)
    if common is None:
        return Path(cwd).name
    common = Path(os.path.realpath(common))
    name = (common.parent if common.name == ".git" else common).name
    return name[:-4] if name.endswith(".git") else name


def run_key(name):
    """A run's name without its date: what tells one PR or topic from another."""
    return re.sub(r"\d{4}-?\d{2}-\d{2}", "", name).strip("-_")


def earlier_run(base, skill, key, budget, tool):
    """The newest stopped run of the skill and tool under base with the same key that this budget reopens."""
    found = []
    for folder in base.glob(f"{skill}-*"):
        record = read_json(folder / "budget.json")
        if (record and record.get("schema") == SCHEMA and record.get("skill") == skill
                and record.get("tool") == tool and record.get("phase") == "stopped" and run_key(folder.name[len(skill) + 1:]) == key
                and isinstance(record.get("spent_usd"), (int, float)) and reopens(record, budget)):
            found.append(((folder / "budget.json").stat().st_mtime, folder))
    return max(found)[1] if found else None


def pointed(cwd, session):
    """The run folders listed in the session's pointer."""
    common = common_dir(cwd)
    if common is None or not session:
        return []
    path = common / "skill-runs" / (re.sub(r"[^A-Za-z0-9._-]", "_", str(session)) + ".json")
    runs = (read_json(path) or {}).get("runs")
    return [r for r in runs if isinstance(r, str)] if isinstance(runs, list) else []


def outer_of(report, skill, cwd):
    """The skill whose live budgeted run this session is in, when it is not `skill`."""
    inside = report.get("skill")
    if not inside or inside == skill:
        return None
    for folder in pointed(cwd, report.get("sessionId")):
        record = read_json(Path(folder) / "budget.json") or {}
        if record.get("skill") == inside and record.get("phase") in RANK:
            return inside
    return None


def has_pointer(cwd, tool):
    """Whether this session may be in a budgeted run: its pointer exists (or the session can't be told apart)."""
    common = common_dir(cwd)
    if common is None:
        return False
    var = IDENTITY_VAR.get(tool)
    if var and os.environ.get(var):
        name = re.sub(r"[^A-Za-z0-9._-]", "_", os.environ[var]) + ".json"
        return (common / "skill-runs" / name).is_file()
    return (common / "skill-runs").is_dir()


def read_session(tool, cwd, skill):
    """(report, failure) of this session's log."""
    try:
        return session_now(tool, cwd, skill), None
    except Stop as error:
        return None, error


def measured(record, path):
    """Measures the run into the record; the reason it could not be read, else None. Never lowers the figure."""
    try:
        if record.get("repo") and common_dir(record["repo"]) is None:
            raise Stop(f"the repo {record['repo']} can't be read", 1)
        if switch(record):
            write_json(path, record)
        found = spend_json([str(path)])
    except Stop as error:
        return str(error)
    for run_id, entry in (found.get("remote") or {}).items():
        record["remote"][run_id] = entry
    record.update(spent_usd=found["spent_usd"], estimated=bool(found.get("estimated")),
                  unpriced=found.get("unpriced") or [], measured=now())
    return None


def start(args):
    cwd = os.path.realpath(os.getcwd())
    if args.run:
        run = Path(os.path.realpath(args.run))
    elif args.name:
        run = Path.home() / ".agents" / "runs" / repo_folder(cwd) / f"{args.skill}-{args.name}"
    else:
        raise Stop("budget: give a <run> folder or --name", 2)
    record = read_json(run / "budget.json")
    tool = tool_of(args.tool, record) if (record is not None or args.tool or session_tool()) else None
    report, failure = None, None
    if tool and tool != "cursor" and SPEND.is_file() and has_pointer(cwd, tool):
        report, failure = read_session(tool, cwd, args.skill)
        outer = outer_of(report, args.skill, cwd) if report else None
        if outer:
            print(f"OK budget inner of={outer}")
            return 0
    budget, source = resolve(args.skill, args.budget, cwd, record)
    if budget is None:
        if record is not None:  # the Setting is unset now: the budget is off for the rest of the run
            with Locked(run):
                record = read_json(run / "budget.json") or record
                record.update(budget_usd=None, enforced=False, why="the budget was turned off for this run",
                              phase="open")
                write_json(run / "budget.json", record)
        print("OK budget off")
        return 0
    warn = float(setting(["get", args.skill, "budget_warn"], cwd) or 0.9)
    tool = tool_of(args.tool, record)
    if report is None and failure is None and tool != "cursor" and SPEND.is_file():
        report, failure = read_session(tool, cwd, args.skill)
    if record is None and not args.run:
        earlier = earlier_run(run.parent, args.skill, run_key(args.name), budget, tool)
        if earlier is not None:
            run = earlier
            record = read_json(run / "budget.json")
            tool = tool_of(args.tool, record)
    if not args.run:
        print(f"run={run}")
    run.mkdir(parents=True, exist_ok=True)
    with Locked(run):
        record = read_json(run / "budget.json")
        resumed = record is not None
        if record and record.get("phase") == "stopped" and not reopens(record, budget):
            print(stopped_line(record))
            return 4
        record = record or {
            "schema": SCHEMA, "skill": args.skill, "repo": repo_of(cwd), "cwd": cwd, "tool": tool,
            "phase": "open", "stretches": [], "remote": {}, "spent_usd": 0, "estimated": False, "unpriced": [],
            "measured": None, "stale": None, "warnings": [], "stops": []}
        measuring = bool(record["stretches"]) and record.get("enforced") is True
        before = record["phase"]
        record.update(repo=repo_of(cwd) or record.get("repo"), cwd=cwd)
        why, where, stale = None, "", None
        if measuring and before != "stopped":
            record.update(tool=tool, budget_usd=budget, warn_at=warn, source=source)
            write_json(run / "budget.json", record)
            stale = measured(record, run / "budget.json")
            if stale:
                stale = f"the spend can't be read: {stale}"
        if resumed and record["spent_usd"] >= budget:  # a run that is already spent stays so, on the last figure
            record.update(tool=tool, budget_usd=budget, warn_at=warn, source=source, enforced=True, why=None,
                          phase="spent")
            if stale:
                record["stale"] = stale
            write_json(run / "budget.json", record)
            print(stopped_line(record))
            return 4
        record.update(tool=tool, budget_usd=budget, warn_at=warn, source=source, enforced=True, why=None)
        record["phase"] = phase_for(record["spent_usd"], budget, warn)
        if tool == "cursor":
            why = "cursor reports no tokens"
        elif not SPEND.is_file():
            why = "skills/telemetry/spend.py is not installed"
        elif failure:
            if measuring:  # the run was being measured: keep its state and say so, as a check does
                stale = stale or f"this session can't be read: {failure}"
            else:
                why = f"this session can't be read: {failure}"
        else:
            session = report.get("sessionId")
            last = record["stretches"][-1] if record["stretches"] else None
            if last and last["session"] == session and not last.get("to"):
                begun = last["from"]  # the open stretch goes on: the line names where it counts from
            else:
                begun = stretch_from(report, record["stretches"], session)
                if last and not last.get("to"):
                    last["to"] = now()
                record["stretches"].append({"session": session, "from": begun, "to": None})
            if report.get("skillStart") and begun == report["skillStart"]:
                where = f"from the start of {args.skill} at {begun}"
            elif begun == report.get("start"):
                where = f"from the start of the session at {begun}"
            else:
                where = f"from {begun}"
        if why:
            record.update(enforced=False, why=why)
        elif stale:
            record["stale"] = stale
        write_json(run / "budget.json", record)
    if stale:
        point(cwd, record["stretches"][-1]["session"], str(run))
        print(f"OK budget ${money(budget)} ({source}) stale: {stale}")
        return 0
    if why:
        print(f"OK budget ${money(budget)} can't be enforced: {why}, so the run goes on without it")
        return 0
    point(cwd, record["stretches"][-1]["session"], str(run))
    print(f"OK budget ${money(budget)} ({source}), counting {where}")
    return 0


def check(args):
    run = Path(os.path.realpath(args.run))
    path = run / "budget.json"
    if not path.is_file():
        return 0
    with Locked(run):
        record = read_json(path)
        if record is None or record.get("schema") != SCHEMA:
            raise Stop(f"budget: {path} is not a budget record", 1)
        tool_of(None, record)
        if record["phase"] == "stopped":
            print(stopped_line(record))
            return 4
        budget = record.get("budget_usd")
        if budget is None:
            print("OK budget off")
            return 0
        if record["phase"] == "done":
            print(status_line(record))
            return 0
        if not record.get("enforced"):
            print(f"OK budget not enforced: {record.get('why')}")
            return 0
        reason = measured(record, path)
        record["stale"] = reason
        line = None
        if not reason:
            new, old = phase_for(record["spent_usd"], budget, record["warn_at"]), record["phase"]
            record["phase"] = max(new, old, key=lambda phase: RANK.get(phase, 0))
            if new == "spent" and old != "spent":
                line = spent_line(record)
            elif new == "winding" and not any(w.get("budget_usd") == budget for w in record["warnings"]):
                record["warnings"].append({"at": now(), "spent_usd": record["spent_usd"], "budget_usd": budget})
                line = warn_line(record)
        write_json(path, record)
    last = record["stretches"][-1]["session"] if record["stretches"] else None
    point(record.get("cwd") or os.getcwd(), last, str(run))
    print(line or status_line(record, reason))
    return CODE.get(record["phase"], 0)


def close(args):
    run = Path(os.path.realpath(args.run))
    path = run / "budget.json"
    if not path.is_file():
        return 0
    with Locked(run):
        record = read_json(path)
        if record is None or record.get("schema") != SCHEMA:
            raise Stop(f"budget: {path} is not a budget record", 1)
        if record["phase"] in ENDED or record.get("budget_usd") is None:
            print(status_line(record) if record.get("budget_usd") is not None else "OK budget off")
            return 0
        reason = measured(record, path) if record.get("enforced") else None
        record["stale"] = reason
        if record["stretches"] and not record["stretches"][-1].get("to"):
            record["stretches"][-1]["to"] = now()
        if args.reason == "budget":
            record["stops"].append({"at": now(), "reason": "budget", "spent_usd": record["spent_usd"],
                                    "budget_usd": record["budget_usd"]})
            record["phase"] = "stopped"
        else:
            record["phase"] = "done"
        write_json(path, record)
    print(status_line(record, reason))
    return 0


def show(args):
    record = read_json(Path(os.path.realpath(args.run)) / "budget.json")
    if record is None:
        return 0
    if record.get("schema") != SCHEMA:
        raise Stop(f"budget: {args.run} holds no budget record", 1)
    budget, phase = record.get("budget_usd"), record["phase"]
    if budget is None:
        print("Budget: off for this run")
        return 0
    spent, ended = record["spent_usd"], phase in ENDED
    if phase == "stopped":
        stop = (record["stops"] or [{}])[-1].get("reason", "budget")
        print(f"Budget: stopped, reason: {stop}")
    elif phase == "done":
        print("Budget: not reached, the work finished")
    else:
        print(f"Budget: {phase}, the run is not closed")
    print(f"Spent: ${usd(spent)} of ${usd(budget)} ({round(100 * spent / budget)}%)" + (", final" if ended else ""))
    if record.get("estimated"):
        priced = [str(u["what"]) for u in record["unpriced"] if u.get("usd") is not None]
        blank = [str(u["what"]) for u in record["unpriced"] if u.get("usd") is None]
        if priced:
            print(f"Estimate: {', '.join(priced)} has no price and counts at the dearest priced model")
        if blank:
            print(f"Not counted: {', '.join(blank)} has no cost and no tokens, so the total may be low")
    if record.get("stale"):
        print(f"Stale: {record['stale']}; the figure is the last one read and covers what was measured before")
    if not record.get("enforced"):
        print(f"Not enforced: {record.get('why')}; the run went on without a limit")
    if phase != "done":
        print(f"Resume: run {record['skill']} again on this run ({args.run}) with --budget {resume_budget(record)} "
              f"or more: over ${usd(resume_over(record))} (the spend and the budget it stopped at), and over "
              f"${usd(spent)} spent divided by the warning point {money(record['warn_at'])}")
    return 0


def switch(record):
    """When this session is another one of the same tool, closes the last stretch and opens one for it; True when
    the record changed."""
    var = IDENTITY_VAR.get(record["tool"])
    if not var or not os.environ.get(var):
        return False
    report = session_now(record["tool"], record.get("cwd") or os.getcwd(), record["skill"])
    session = report.get("sessionId")
    stretches = record["stretches"]
    if not session or (stretches and stretches[-1]["session"] == session and not stretches[-1].get("to")):
        return False
    if stretches and not stretches[-1].get("to"):
        stretches[-1]["to"] = now()
    stretches.append({"session": session, "from": stretch_from(report, stretches, session), "to": None})
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("start")
    one.add_argument("run", nargs="?")
    one.add_argument("--skill", required=True)
    one.add_argument("--name")
    one.add_argument("--tool")
    one.add_argument("--budget")
    for name in ("check", "show"):
        commands.add_parser(name).add_argument("run")
    three = commands.add_parser("close")
    three.add_argument("run")
    three.add_argument("reason", choices=("budget", "done"))
    args = parser.parse_args()
    try:
        return {"start": start, "check": check, "close": close, "show": show}[args.command](args)
    except Stop as error:
        print(error, file=sys.stderr)
        return error.code


if __name__ == "__main__":
    sys.exit(main())
