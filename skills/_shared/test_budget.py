"""Tests for budget.py: the CLI in a throwaway HOME and git repo, with Claude Code sessions written by hand."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUDGET = HERE / "budget.py"
SPEND = ROOT / "skills" / "telemetry" / "spend.py"
SKILL = "build-epic"
SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")
MODEL = "claude-opus-5-5"


def at(second, day="2026-12-14"):
    return f"{day}T10:{second // 60:02d}:{second % 60:02d}.000Z"


def turn(second, model=MODEL):
    return {"type": "assistant", "timestamp": at(second), "requestId": f"q{second}", "message": {
        "id": f"msg_{second}", "model": model, "role": "assistant", "content": [{"type": "text", "text": "ok"}],
        "usage": {"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
                  "cache_creation_input_tokens": 200,
                  "cache_creation": {"ephemeral_5m_input_tokens": 200, "ephemeral_1h_input_tokens": 0}}}}


def human(second, text="hi"):
    return {"type": "user", "timestamp": at(second), "message": {"role": "user", "content": text}}


def invoke(second, skill=SKILL):
    return [{"type": "user", "timestamp": at(second), "message": {"role": "user", "content":
             f"<command-message>{skill}</command-message>\n<command-name>/{skill}</command-name>\n<command-args></command-args>"}},
            {"type": "user", "timestamp": at(second), "message": {"role": "user", "content": [
                {"type": "text", "text": f"Base directory for this skill: /home/me/.claude/skills/{skill}"}]}}]


class Base(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in SESSION_ENV + ("DOTAGENTS_BUDGET_USD", "DOTAGENTS_BUDGET_WARN", "XDG_DATA_HOME", "CODEX_HOME"):
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.home = self.tmp / "home"
        self.home.mkdir()
        os.environ["HOME"] = str(self.home)
        os.environ["XDG_CONFIG_HOME"] = str(self.home / ".config")
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.run_folder = self.tmp / "runs" / "epic"
        # This checkout's settings command comes first on PATH, whatever `settings` the caller's PATH holds.
        shim = self.tmp / "shim"
        shim.mkdir()
        (shim / "settings").write_text(f'#!/bin/sh\nexec bash "{ROOT / "scripts" / "settings.sh"}" "$@"\n',
                                       encoding="utf-8")
        (shim / "settings").chmod(0o755)
        os.environ["PATH"] = f"{shim}{os.pathsep}{os.environ.get('PATH', '')}"

    def budget(self, *args, cwd=None, env=None):
        return subprocess.run([sys.executable, "-I", str(BUDGET), *args], capture_output=True, encoding="utf-8",
                              cwd=str(cwd or self.repo), env={**os.environ, **(env or {})})

    def start(self, *args, **kw):
        return self.budget("start", str(self.run_folder), "--skill", SKILL, *args, **kw)

    def check(self, **kw):
        return self.budget("check", str(self.run_folder), **kw)

    def record(self):
        return json.loads((self.run_folder / "budget.json").read_text(encoding="utf-8"))

    def pointer(self, session):
        path = self.repo / ".git" / "skill-runs" / f"{session}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def session(self, name, entries):
        project = re.sub(r"[^A-Za-z0-9-]", "-", str(self.repo))
        path = self.home / ".claude" / "projects" / project / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    def in_session(self, name, entries=None):
        self.session(name, entries or [human(0), turn(1)])
        os.environ["CLAUDE_CODE_SESSION_ID"] = name

    def remote_run(self, run, result, for_run=None):
        folder = self.repo / ".git" / "remote-agent" / run
        folder.mkdir(parents=True)
        (folder / "run.json").write_text(json.dumps(
            {"run": run, "name": "01-02", "state": "done", "pid": 2 ** 22 + 1, "for_run": str(for_run or self.run_folder)}),
            encoding="utf-8")
        (folder / "result.json").write_text(json.dumps({"run": run, "name": "01-02", **result}), encoding="utf-8")
        return folder


class StartBudget(Base):
    def test_with_no_budget_and_no_setting_start_says_off_and_creates_no_file(self):
        proc = self.start("--tool", "claude")
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget off\n"), proc.stderr)
        self.assertFalse(self.run_folder.exists())
        self.assertFalse((self.repo / ".git" / "skill-runs").exists())

    def test_check_on_a_run_with_no_record_prints_nothing_and_exits_0(self):
        proc = self.check()
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))
        self.run_folder.mkdir(parents=True)
        proc = self.check()
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_the_flag_beats_the_setting_and_is_recorded_as_the_flag(self):
        self.in_session("s1")
        os.environ["DOTAGENTS_BUDGET_USD"] = "9"
        proc = self.start("--budget", "2.5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = self.record()
        self.assertEqual((record["budget_usd"], record["source"]), (2.5, "flag"))

    def test_the_setting_is_used_with_no_flag_and_its_level_is_recorded(self):
        self.in_session("s1")
        (self.repo / ".agents").mkdir()
        (self.repo / ".agents" / "settings.json").write_text(json.dumps({"budget_usd": 7, "budget_warn": 0.8}),
                                                              encoding="utf-8")
        self.assertEqual(self.start().returncode, 0)
        record = self.record()
        self.assertEqual((record["budget_usd"], record["source"], record["warn_at"]), (7, "repo", 0.8))
        self.run_folder.joinpath("budget.json").unlink()
        machine = self.home / ".config" / "dotagents"
        machine.mkdir(parents=True)
        (machine / "settings.json").write_text(json.dumps({"budget_usd": 3}), encoding="utf-8")
        (self.repo / ".agents" / "settings.json").unlink()
        self.assertEqual(self.start().returncode, 0)
        record = self.record()
        self.assertEqual((record["budget_usd"], record["source"], record["warn_at"]), (3, "machine", 0.9))

    def test_a_budget_that_is_zero_negative_or_not_a_number_exits_2_with_one_line(self):
        for bad in ("0", "-1", "abc", "nan"):
            proc = self.start("--budget", bad, "--tool", "claude")
            self.assertEqual(proc.returncode, 2, bad)
            self.assertEqual(len(proc.stderr.strip().splitlines()), 1, bad)
            self.assertEqual(proc.stdout, "")
        self.assertFalse(self.run_folder.exists())

    def test_a_bad_setting_exits_1_with_the_settings_commands_message(self):
        want = subprocess.run(["bash", str(ROOT / "scripts" / "settings.sh"), "get", SKILL, "budget_usd"],
                              capture_output=True, encoding="utf-8", cwd=str(self.repo),
                              env={**os.environ, "DOTAGENTS_BUDGET_USD": "abc"})
        self.assertEqual(want.returncode, 1)
        proc = self.start("--tool", "claude", env={"DOTAGENTS_BUDGET_USD": "abc"})
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stderr.strip(), want.stderr.strip())
        self.assertIn("abc", proc.stderr)
        self.assertFalse(self.run_folder.exists())


class Stretch(Base):
    def test_the_stretch_starts_at_the_skills_invocation_and_the_line_says_so(self):
        self.in_session("s1", [human(0, "earlier work"), turn(1), *invoke(10), turn(11)])
        proc = self.start("--budget", "25")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("start of build-epic", proc.stdout)
        self.assertEqual(self.record()["stretches"], [{"session": "s1", "from": at(10), "to": None}])
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)

    def test_with_no_invocation_in_the_log_it_starts_at_the_sessions_start_and_says_so(self):
        self.in_session("s1", [human(3, "just a prompt"), turn(4)])
        proc = self.start("--budget", "25")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("start of the session", proc.stdout)
        self.assertEqual(self.record()["stretches"], [{"session": "s1", "from": at(3), "to": None}])

    def test_the_record_has_the_keys_of_the_shared_fixture(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        fixture = json.loads((ROOT / "skills" / "telemetry" / "fixtures" / "budget.json").read_text(encoding="utf-8"))
        record = self.record()
        self.assertEqual(set(record), set(fixture))
        self.assertEqual((record["schema"], record["skill"], record["tool"], record["phase"], record["enforced"],
                          record["why"], record["repo"], record["cwd"]),
                         ("skill-budget/v1", SKILL, "claude", "open", True, None, str(self.repo), str(self.repo)))


class Tool(Base):
    def test_the_flag_beats_the_record_and_the_record_beats_the_session_variables(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25", "--tool", "cursor").returncode, 0)
        self.assertEqual(self.record()["tool"], "cursor")
        # the record's tool is kept when no flag is given, though the session says claude
        self.assertEqual(self.start("--budget", "26").returncode, 0)
        self.assertEqual(self.record()["tool"], "cursor")
        self.assertEqual(self.start("--budget", "26", "--tool", "claude").returncode, 0)
        self.assertEqual(self.record()["tool"], "claude")

    def test_each_tools_session_variable_names_the_tool(self):
        for var, tool in (("PI_SESSION_FILE", "pi"), ("OPENCODE_SESSION_ID", "opencode"), ("CODEX_THREAD_ID", "codex"),
                          ("CLAUDECODE", "claude")):
            run = self.tmp / f"run-{tool}"
            proc = self.budget("start", str(run), "--skill", SKILL, "--budget", "5", env={var: "x"})
            self.assertEqual(proc.returncode, 0, (var, proc.stderr))
            self.assertEqual(json.loads((run / "budget.json").read_text(encoding="utf-8"))["tool"], tool)

    def test_with_no_flag_no_record_and_no_variable_it_exits_2_asking_for_the_tool(self):
        proc = self.start("--budget", "25")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--tool", proc.stderr)
        self.assertEqual(len(proc.stderr.strip().splitlines()), 1)
        self.assertFalse(self.run_folder.exists())

    def test_an_unknown_tool_exits_2(self):
        self.assertEqual(self.start("--budget", "25", "--tool", "emacs").returncode, 2)


class NotEnforced(Base):
    def test_on_cursor_start_says_so_in_one_line_records_why_and_check_exits_0(self):
        proc = self.start("--budget", "25", "--tool", "cursor")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertIn("can't be enforced", proc.stdout)
        self.assertIn("no tokens", proc.stdout)
        record = self.record()
        self.assertEqual((record["enforced"], record["why"]), (False, "cursor reports no tokens"))
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual(self.record(), record)

    def test_with_no_spend_script_it_says_so_with_its_own_reason_and_goes_on(self):
        self.in_session("s1")
        fake = self.tmp / "core"
        (fake / "skills" / "_shared").mkdir(parents=True)
        (fake / "skills" / "_shared" / "budget.py").write_bytes(BUDGET.read_bytes())
        (fake / "scripts").mkdir()
        (fake / "scripts" / "settings.sh").symlink_to(ROOT / "scripts" / "settings.sh")
        proc = subprocess.run([sys.executable, "-I", str(fake / "skills" / "_shared" / "budget.py"), "start",
                               str(self.run_folder), "--skill", SKILL, "--budget", "25"], capture_output=True,
                              encoding="utf-8", cwd=str(self.repo), env=dict(os.environ))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("can't be enforced", proc.stdout)
        record = self.record()
        self.assertFalse(record["enforced"])
        self.assertIn("spend.py", record["why"])
        self.assertNotIn("no tokens", record["why"])

    def test_a_session_that_cannot_be_read_is_not_enforced_and_the_run_goes_on(self):
        os.environ["CLAUDE_CODE_SESSION_ID"] = "gone"
        proc = self.start("--budget", "25")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("can't be enforced", proc.stdout)
        self.assertFalse(self.record()["enforced"])

    def test_a_start_that_cannot_read_the_session_keeps_an_enforced_run_enforced_and_stale(self):
        self.in_session("s1", [*invoke(0), turn(1)])
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        self.assertEqual(self.check().returncode, 0)
        before = self.record()
        os.environ["CLAUDE_CODE_SESSION_ID"] = "gone"
        proc = self.start("--budget", "30")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertIn("stale:", proc.stdout)
        record = self.record()
        self.assertEqual((record["enforced"], record["budget_usd"], record["spent_usd"], record["phase"]),
                         (True, 30, before["spent_usd"], before["phase"]))
        self.assertTrue(record["stale"])
        os.environ["CLAUDE_CODE_SESSION_ID"] = "s1"
        proc = self.check()
        self.assertIn("of $30", proc.stdout)
        self.assertNotIn("stale", proc.stdout)
        self.assertIsNone(self.record()["stale"])


class Check(Base):
    def started(self, entries=None, budget="25"):
        self.in_session("s1", entries or [*invoke(0), turn(1)])
        proc = self.start("--budget", budget)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_check_prints_the_phase_the_spend_the_budget_and_the_percentage(self):
        self.started()
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertRegex(proc.stdout, r"^OK budget open spent=\$0\.0\d of \$25 \(0%\)\n$")
        record = self.record()
        self.assertGreater(record["spent_usd"], 0)
        self.assertIsNotNone(record["measured"])
        self.assertIsNone(record["stale"])

    def test_the_percentage_is_the_spend_over_the_budget(self):
        self.started(budget="0.04")
        out = self.check().stdout
        spent = self.record()["spent_usd"]
        self.assertIn(f"({round(100 * spent / 0.04)}%)", out)
        self.assertIn("of $0.04", out)

    def test_a_model_with_no_price_is_named_as_an_estimate(self):
        self.started([*invoke(0), turn(1, model="gpt-unpriced-9")])
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip().endswith("estimate: gpt-unpriced-9"), proc.stdout)
        record = self.record()
        self.assertTrue(record["estimated"])
        self.assertEqual([u["what"] for u in record["unpriced"]], ["gpt-unpriced-9"])

    def test_another_session_of_the_same_tool_closes_the_last_stretch_and_opens_one(self):
        self.started()
        self.in_session("s2", [human(30, "elsewhere"), turn(31)])
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        stretches = self.record()["stretches"]
        self.assertEqual([s["session"] for s in stretches], ["s1", "s2"])
        self.assertIsNotNone(stretches[0]["to"])
        self.assertEqual(stretches[1], {"session": "s2", "from": at(30), "to": None})
        self.assertEqual(self.pointer("s2"), {"runs": [str(self.run_folder)]})

    def test_the_first_check_in_a_new_session_already_counts_its_turns_and_a_failing_read_keeps_the_switch(self):
        fake = self.tmp / "core"
        (fake / "skills" / "_shared").mkdir(parents=True)
        (fake / "skills" / "telemetry").mkdir()
        (fake / "scripts").mkdir()
        (fake / "scripts" / "settings.sh").symlink_to(ROOT / "scripts" / "settings.sh")
        (fake / "skills" / "_shared" / "budget.py").write_bytes(BUDGET.read_bytes())
        flag = self.tmp / "fail-spend"
        (fake / "skills" / "telemetry" / "spend.py").write_text(
            "import os, subprocess, sys\n"
            f"if '--session-now' not in sys.argv and os.path.exists({str(flag)!r}):\n"
            "    print('spend: broken', file=sys.stderr)\n"
            "    sys.exit(1)\n"
            f"sys.exit(subprocess.call([sys.executable, '-I', {str(SPEND)!r}, *sys.argv[1:]]))\n", encoding="utf-8")

        def run(*argv):
            proc = subprocess.run([sys.executable, "-I", str(fake / "skills" / "_shared" / "budget.py"), *argv,],
                                  capture_output=True, encoding="utf-8", cwd=str(self.repo), env=dict(os.environ))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return proc.stdout

        self.in_session("s1", [*invoke(0), turn(1)])
        run("start", str(self.run_folder), "--skill", SKILL, "--budget", "25")
        run("check", str(self.run_folder))
        self.in_session("s2", [*invoke(30), turn(31), turn(32), turn(33)])
        first = run("check", str(self.run_folder))
        second = run("check", str(self.run_folder))
        self.assertEqual(first, second)
        record = self.record()
        self.assertIsNotNone(record["stretches"][0]["to"])
        solo = record["spent_usd"]
        self.in_session("s3", [*invoke(60), turn(61)])
        flag.write_text("x", encoding="utf-8")
        line = run("check", str(self.run_folder))
        self.assertIn("stale:", line)
        record = self.record()
        self.assertEqual([s["session"] for s in record["stretches"]], ["s1", "s2", "s3"])
        self.assertIsNotNone(record["stretches"][1]["to"])
        self.assertEqual(record["spent_usd"], solo)
        self.assertTrue(record["stale"])

    def test_with_no_session_variable_it_stays_on_the_recorded_session(self):
        self.started()
        self.session("s2", [human(30), turn(31)])
        del os.environ["CLAUDE_CODE_SESSION_ID"]
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual([s["session"] for s in self.record()["stretches"]], ["s1"])
        self.assertIsNone(self.record()["stretches"][0]["to"])

    def test_a_new_session_starts_its_stretch_at_the_skills_invocation_there(self):
        self.started()
        self.in_session("s2", [human(30, "unrelated"), turn(31), *invoke(40), turn(41)])
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual(self.record()["stretches"][1], {"session": "s2", "from": at(40), "to": None})

    def test_a_new_session_with_no_invocation_starts_at_its_start(self):
        self.started()
        self.in_session("s2", [human(30, "elsewhere"), turn(31)])
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual(self.record()["stretches"][1]["from"], at(30))

    def test_back_in_an_earlier_session_the_new_stretch_starts_where_its_old_one_ended(self):
        self.started()
        self.in_session("s2", [human(30), turn(31)])
        self.assertEqual(self.check().returncode, 0)
        self.in_session("s1")
        self.assertEqual(self.check().returncode, 0)
        stretches = self.record()["stretches"]
        self.assertEqual([s["session"] for s in stretches], ["s1", "s2", "s1"])
        self.assertEqual(stretches[2]["from"], stretches[0]["to"])

    def test_a_second_start_in_the_same_session_names_where_the_open_stretch_counts_from(self):
        self.in_session("s1", [*invoke(10), turn(11)])
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        self.in_session("s1", [*invoke(10), turn(11), *invoke(20), turn(21)])
        proc = self.start("--budget", "25")
        self.assertIn(at(10), proc.stdout)
        self.assertNotIn(at(20), proc.stdout)
        self.assertEqual(self.record()["stretches"][0]["from"], at(10))

    def test_the_same_session_again_opens_no_stretch(self):
        self.started()
        self.check()
        self.check()
        self.assertEqual(len(self.record()["stretches"]), 1)

    def test_when_the_spend_cannot_be_read_it_keeps_the_last_figure_and_phase_and_says_so(self):
        self.started()
        self.check()
        before = self.record()
        record = dict(before, phase="winding")
        (self.run_folder / "budget.json").write_text(json.dumps(record), encoding="utf-8")
        (self.home / ".claude").rename(self.home / ".claude-gone")
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertIn("stale:", proc.stdout)
        self.assertIn("winding", proc.stdout)
        after = self.record()
        self.assertEqual((after["spent_usd"], after["phase"], after["measured"]),
                         (before["spent_usd"], "winding", before["measured"]))
        self.assertTrue(after["stale"])
        # and a later good read clears it
        (self.home / ".claude-gone").rename(self.home / ".claude")
        self.assertEqual(self.check().returncode, 0)
        self.assertIsNone(self.record()["stale"])

    def test_a_returned_remote_runs_figure_is_copied_into_the_record_and_survives_pruning(self):
        self.started()
        folder = self.remote_run("agent-1", {"total_cost_usd": 1.5, "harness": "claude"})
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.record()["remote"], {"agent-1": {"name": "01-02", "usd": 1.5, "basis": "result"}})
        self.assertGreaterEqual(self.record()["spent_usd"], 1.5)
        for name in ("run.json", "result.json"):
            (folder / name).unlink()
        folder.rmdir()
        self.assertEqual(self.check().returncode, 0)
        self.assertEqual(self.record()["remote"]["agent-1"]["usd"], 1.5)
        self.assertGreaterEqual(self.record()["spent_usd"], 1.5)

    def test_a_remote_run_of_another_run_is_not_copied(self):
        self.started()
        self.remote_run("agent-2", {"total_cost_usd": 4.0, "harness": "claude"}, for_run=self.tmp / "other")
        self.check()
        self.assertEqual(self.record()["remote"], {})


class Pointer(Base):
    def test_start_lists_the_run_in_the_sessions_pointer_once_newest_last(self):
        self.in_session("s1")
        other = self.tmp / "runs" / "other"
        for run in (self.run_folder, other, self.run_folder):
            proc = self.budget("start", str(run), "--skill", SKILL, "--budget", "5")
            self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.pointer("s1"), {"runs": [str(other), str(self.run_folder)]})

    def test_the_run_is_written_as_its_absolute_real_path(self):
        self.in_session("s1")
        (self.tmp / "runs").mkdir()
        link = self.tmp / "link"
        link.symlink_to(self.tmp / "runs")
        proc = self.budget("start", str(link / "epic"), "--skill", SKILL, "--budget", "5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.pointer("s1"), {"runs": [str(self.tmp / "runs" / "epic")]})

    def test_outside_a_git_repo_no_pointer_is_written_and_nothing_fails(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        project = re.sub(r"[^A-Za-z0-9-]", "-", str(plain))
        path = self.home / ".claude" / "projects" / project / "p1.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(human(0)) + "\n" + json.dumps(turn(1)) + "\n", encoding="utf-8")
        os.environ["CLAUDE_CODE_SESSION_ID"] = "p1"
        proc = self.start("--budget", "5", cwd=plain)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.record()["repo"], None)
        self.assertEqual(self.check(cwd=plain).returncode, 0)
        self.assertEqual(list(self.tmp.rglob("skill-runs")), [])


class Concurrent(Base):
    def test_calls_at_once_leave_a_valid_record_and_a_pointer_with_every_run(self):
        self.in_session("s1")
        runs = [self.tmp / "runs" / f"r{i}" for i in range(6)]
        procs = [subprocess.Popen([sys.executable, "-I", str(BUDGET), "start", str(r), "--skill", SKILL, "--budget",
                                   "5"], cwd=str(self.repo), env=dict(os.environ), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, encoding="utf-8") for r in runs]
        for proc in procs:
            out, err = proc.communicate()
            self.assertEqual(proc.returncode, 0, err)
        self.assertEqual(sorted(self.pointer("s1")["runs"]), sorted(str(r) for r in runs))

    def test_two_checks_at_once_leave_a_valid_record_with_both_remote_runs(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        self.remote_run("agent-1", {"total_cost_usd": 1.0, "harness": "claude"})
        self.remote_run("agent-2", {"total_cost_usd": 2.0, "harness": "claude"})
        procs = [subprocess.Popen([sys.executable, "-I", str(BUDGET), "check", str(self.run_folder)],
                                  cwd=str(self.repo), env=dict(os.environ), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, encoding="utf-8") for _ in range(4)]
        for proc in procs:
            _, err = proc.communicate()
            self.assertEqual(proc.returncode, 0, err)
        record = self.record()
        self.assertEqual(sorted(record["remote"]), ["agent-1", "agent-2"])
        self.assertEqual([p.name for p in self.run_folder.iterdir()], ["budget.json"])

    def test_a_start_and_a_switching_check_at_once_lose_neither_change(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        self.in_session("s2", [human(30), turn(31)])
        env = dict(os.environ)
        procs = [subprocess.Popen([sys.executable, "-I", str(BUDGET), *argv], cwd=str(self.repo), env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
                 for argv in (["check", str(self.run_folder)],
                              ["start", str(self.run_folder), "--skill", SKILL, "--budget", "30"])]
        for proc in procs:
            _, err = proc.communicate()
            self.assertEqual(proc.returncode, 0, err)
        record = self.record()
        self.assertEqual(record["budget_usd"], 30)
        self.assertEqual([s["session"] for s in record["stretches"]], ["s1", "s2"])


if __name__ == "__main__":
    unittest.main()
