#!/usr/bin/env python3
"""The budget record of a skill run: the only writer of `<run>/budget.json` and of the session's pointer.

    budget.py start <run> --skill <skill> [--tool <tool>] [--budget <usd>]
    budget.py check <run>

start resolves the budget (`--budget`, else the `budget_usd` Setting for the skill in this repo), writes the record and
the session's pointer, and prints one line. With no budget it writes nothing and prints `OK budget off`.
check measures the run through `../telemetry/spend.py` (called by path, never imported, so core works without it),
updates the record and prints one line: `OK budget <phase> spent=$<x> of $<y> (<z>%)`.

The record is `skill-budget/v1` (skills/telemetry/fixtures/budget.json holds one). A stretch is one session's part of
the run: it starts at the skill's invocation in that session, or at the session's start when the log shows none.
The pointer `<common git dir>/skill-runs/<session id>.json` lists the run folders of that session, newest last.

Exit: 0 done (also when nothing is measured), 1 the Setting or the measuring failed, 2 a bad argument.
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
    found = shutil.which("settings")
    if found:
        return [found]
    home = Path.home() / ".agents" / "bin" / "settings"
    if home.exists():
        return [str(home)]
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


def resolve(skill, flag, cwd):
    """(budget in USD, source) or (None, None); (warn fraction) is read only when there is a budget."""
    if flag is not None:
        return positive(flag, "--budget"), "flag"
    value = setting(["get", skill, "budget_usd"], cwd)
    if not value:
        return None, None
    if os.environ.get("DOTAGENTS_BUDGET_USD"):
        source = "flag"
    else:
        source = "repo" if setting(["get", skill, "budget_usd", "--repo"], cwd) else "machine"
    return positive(value, "the budget_usd Setting"), source


def tool_of(flag, record):
    tool = flag or (record or {}).get("tool")
    if not tool:
        tool = next((name for name, var in SESSION_VARS if os.environ.get(var)), None)
    if not tool:
        raise Stop("budget: cannot tell which tool this session runs in; pass --tool "
                   "<claude|codex|pi|opencode|cursor>", 2)
    if tool not in TOOLS:
        raise Stop(f"budget: unknown tool {tool!r}; use one of {', '.join(TOOLS)}", 2)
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


def start(args):
    run = Path(os.path.realpath(args.run))
    cwd = os.path.realpath(os.getcwd())
    budget, source = resolve(args.skill, args.budget, cwd)
    if budget is None:
        print("OK budget off")
        return 0
    warn = float(setting(["get", args.skill, "budget_warn"], cwd) or 0.9)
    tool = tool_of(args.tool, read_json(run / "budget.json"))
    run.mkdir(parents=True, exist_ok=True)
    with Locked(run):
        record = read_json(run / "budget.json")
        record = record or {
            "schema": SCHEMA, "skill": args.skill, "repo": repo_of(cwd), "cwd": cwd, "tool": tool,
            "phase": "open", "stretches": [], "remote": {}, "spent_usd": 0, "estimated": False, "unpriced": [],
            "measured": None, "stale": None, "warnings": [], "stops": []}
        measuring = bool(record["stretches"]) and record.get("enforced") is True
        record.update(tool=tool, budget_usd=budget, warn_at=warn, source=source, enforced=True, why=None)
        why, where, stale = None, "", None
        if tool == "cursor":
            why = "cursor reports no tokens"
        elif not SPEND.is_file():
            why = "skills/telemetry/spend.py is not installed"
        else:
            try:
                report = session_now(tool, cwd, args.skill)
            except Stop as error:
                if measuring:  # the run was being measured: keep its state and say so, as a check does
                    stale = f"this session can't be read: {error}"
                else:
                    why = f"this session can't be read: {error}"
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
        budget = record["budget_usd"]
        if not record.get("enforced"):
            print(f"OK budget not enforced: {record.get('why')}")
            return 0
        reason = None
        try:
            if switch(record):
                write_json(path, record)
            found = spend_json([str(path)])
        except Stop as error:
            reason = str(error)
        else:
            for run_id, entry in (found.get("remote") or {}).items():
                record["remote"][run_id] = entry
            record.update(spent_usd=found["spent_usd"], estimated=bool(found.get("estimated")),
                          unpriced=found.get("unpriced") or [], measured=now())
        record["stale"] = reason
        write_json(path, record)
    last = record["stretches"][-1]["session"] if record["stretches"] else None
    point(record.get("cwd") or os.getcwd(), last, str(run))
    spent = record["spent_usd"]
    line = (f"OK budget {record['phase']} spent=${usd(spent)} of ${money(budget)} "
            f"({round(100 * spent / budget)}%)")
    if reason:
        line += f" stale: {reason}"
    elif record["estimated"]:
        line += " estimate: " + ", ".join(str(u["what"]) for u in record["unpriced"])
    print(line)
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
    one.add_argument("run")
    one.add_argument("--skill", required=True)
    one.add_argument("--tool")
    one.add_argument("--budget")
    two = commands.add_parser("check")
    two.add_argument("run")
    args = parser.parse_args()
    try:
        return start(args) if args.command == "start" else check(args)
    except Stop as error:
        print(error, file=sys.stderr)
        return error.code


if __name__ == "__main__":
    sys.exit(main())
