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


class SettingsCommand(Base):
    def test_the_settings_command_in_the_home_folder_comes_before_another_one_on_path(self):
        home_bin = self.home / ".agents" / "bin"
        home_bin.mkdir(parents=True)
        (home_bin / "settings").write_text("#!/bin/sh\necho from-home\n", encoding="utf-8")
        (home_bin / "settings").chmod(0o755)
        other = self.tmp / "other"
        other.mkdir()
        (other / "settings").write_text("#!/bin/sh\necho from-path\n", encoding="utf-8")
        (other / "settings").chmod(0o755)
        os.environ["PATH"] = f"{other}{os.pathsep}{os.environ['PATH']}"
        sys.path.insert(0, str(HERE))
        self.addCleanup(sys.path.remove, str(HERE))
        import budget
        self.assertEqual(budget.settings_command(), [str(home_bin / "settings")])

    def test_with_no_home_one_the_settings_command_on_path_is_used(self):
        sys.path.insert(0, str(HERE))
        self.addCleanup(sys.path.remove, str(HERE))
        import budget
        self.assertEqual(budget.settings_command(), [str(self.tmp / "shim" / "settings")])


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
    def test_a_record_holds_one_tool_and_another_tool_exits_2_naming_it_and_changes_nothing(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25", "--tool", "cursor").returncode, 0)
        before = (self.run_folder / "budget.json").read_bytes()
        for args in (("--budget", "26"), ("--budget", "26", "--tool", "claude")):
            proc = self.start(*args)
            self.assertEqual(proc.returncode, 2, proc.stderr)
            self.assertEqual(len(proc.stderr.strip().splitlines()), 1)
            self.assertIn("cursor", proc.stderr)
        proc = self.check()
        self.assertEqual(proc.returncode, 2)
        self.assertIn("cursor", proc.stderr)
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), before)
        self.assertEqual(self.start("--budget", "26", "--tool", "cursor").returncode, 0)

    def test_with_the_setting_unset_start_from_another_tool_exits_2_and_changes_nothing(self):
        (self.repo / ".agents").mkdir()
        settings = self.repo / ".agents" / "settings.json"
        settings.write_text(json.dumps({"budget_usd": 25}), encoding="utf-8")
        self.in_session("s1")
        self.assertEqual(self.start().returncode, 0)
        saved = (self.run_folder / "budget.json").read_bytes()
        settings.unlink()
        proc = self.start("--tool", "codex")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn("claude", proc.stderr)
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), saved)

    def test_with_no_session_variable_the_records_tool_is_kept(self):
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        del os.environ["CLAUDE_CODE_SESSION_ID"]
        self.assertEqual(self.start("--budget", "26").returncode, 0)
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
        self.assertEqual(proc.returncode, 3, proc.stderr)  # the phase is kept, and the exit code is its own
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertIn("stale:", proc.stdout)
        self.assertIn("winding", proc.stdout)
        after = self.record()
        self.assertEqual((after["spent_usd"], after["phase"], after["measured"]),
                         (before["spent_usd"], "winding", before["measured"]))
        self.assertTrue(after["stale"])
        # and a later good read clears it
        (self.home / ".claude-gone").rename(self.home / ".claude")
        self.assertEqual(self.check().returncode, 3)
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


class PolicyBase(Base):
    """Helpers for the phase and resume tests; it holds no test."""

    def run_at(self, usd, budget="25", entries=None, **kw):
        """A started run whose spend is the remote run's `usd` plus the few cents of the orchestrator's one turn."""
        self.in_session("s1", entries or [*invoke(0), turn(1)])
        proc = self.start("--budget", budget, *kw.get("args", ()))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        if usd:
            self.remote_run(f"agent-{usd}", {"total_cost_usd": usd, "harness": "claude"})


class Policy(PolicyBase):
    """Phases, closing and the report block."""

    def test_below_the_warning_point_check_exits_0_and_the_phase_stays_open(self):
        self.run_at(20)
        proc = self.check()
        self.assertEqual((proc.returncode, self.record()["phase"]), (0, "open"))
        self.assertTrue(proc.stdout.startswith("OK budget open"), proc.stdout)

    def test_at_the_warning_point_the_phase_is_winding_exit_3_and_only_the_first_call_prints_the_line(self):
        self.run_at(22.55)
        first = self.check()
        self.assertEqual(first.returncode, 3, first.stderr)
        self.assertRegex(first.stdout, r"^Budget: \$22\.\d\d of \$25\.00 spent \(90%\)\. No new subagent or remote run "
                                       r"starts; those running finish\.\n$")
        self.assertEqual(self.record()["phase"], "winding")
        self.assertEqual(len(self.record()["warnings"]), 1)
        self.assertEqual(self.record()["warnings"][0]["budget_usd"], 25)
        later = self.check()
        self.assertEqual(later.returncode, 3)
        self.assertNotIn("Budget:", later.stdout)
        self.assertTrue(later.stdout.startswith("OK budget winding"), later.stdout)
        self.assertEqual(len(self.record()["warnings"]), 1)

    def test_at_the_budget_the_phase_is_spent_and_exit_4(self):
        self.run_at(25.5)
        proc = self.check()
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertEqual(self.record()["phase"], "spent")
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertRegex(proc.stdout, r"^Budget: \$25\.\d\d of \$25\.00 spent \(10\d%\)")
        again = self.check()
        self.assertEqual(again.returncode, 4)
        self.assertTrue(again.stdout.startswith("OK budget spent"), again.stdout)

    def test_one_step_from_under_the_warning_point_to_over_the_budget_prints_a_single_line(self):
        self.run_at(5)
        self.assertEqual(self.check().returncode, 0)
        self.remote_run("agent-big", {"total_cost_usd": 30, "harness": "claude"})
        proc = self.check()
        self.assertEqual(proc.returncode, 4)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertEqual(self.record()["phase"], "spent")

    def test_with_a_warning_point_of_1_the_warning_and_the_budget_are_the_same_point(self):
        os.environ["DOTAGENTS_BUDGET_WARN"] = "1"
        self.run_at(24)
        self.assertEqual(self.check().returncode, 0)
        self.remote_run("agent-more", {"total_cost_usd": 2, "harness": "claude"})
        proc = self.check()
        self.assertEqual(proc.returncode, 4)
        self.assertEqual(len(proc.stdout.strip().splitlines()), 1)
        self.assertEqual(self.record()["warnings"], [])

    def test_a_spend_that_cannot_be_read_never_moves_the_phase(self):
        self.run_at(0)
        self.assertEqual(self.check().returncode, 0)
        (self.home / ".claude").rename(self.home / ".claude-gone")
        proc = self.check()
        self.assertEqual(proc.returncode, 0)
        self.assertIn("stale:", proc.stdout)
        self.assertEqual(self.record()["phase"], "open")

    def test_close_budget_measures_again_records_the_stop_and_closes_the_stretch_and_twice_changes_nothing(self):
        self.run_at(22.55)
        self.check()
        self.remote_run("agent-late", {"total_cost_usd": 3, "harness": "claude"})
        proc = self.budget("close", str(self.run_folder), "budget")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = self.record()
        self.assertEqual(record["phase"], "stopped")
        self.assertGreaterEqual(record["spent_usd"], 25.5)
        self.assertEqual(len(record["stops"]), 1)
        self.assertEqual((record["stops"][0]["reason"], record["stops"][0]["spent_usd"], record["stops"][0]["budget_usd"]),
                         ("budget", record["spent_usd"], 25))
        self.assertIsNotNone(record["stretches"][-1]["to"])
        self.assertEqual(len(record["warnings"]), 1)
        saved = (self.run_folder / "budget.json").read_bytes()
        self.assertEqual(self.budget("close", str(self.run_folder), "budget").returncode, 0)
        self.assertEqual(self.budget("close", str(self.run_folder), "done").returncode, 0)
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), saved)

    def test_close_done_ends_the_run_with_no_stop_and_twice_changes_nothing(self):
        self.run_at(1)
        self.assertEqual(self.budget("close", str(self.run_folder), "done").returncode, 0)
        record = self.record()
        self.assertEqual((record["phase"], record["stops"]), ("done", []))
        self.assertIsNotNone(record["stretches"][-1]["to"])
        saved = (self.run_folder / "budget.json").read_bytes()
        self.assertEqual(self.budget("close", str(self.run_folder), "done").returncode, 0)
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), saved)
        self.assertEqual(self.check().returncode, 0)

    def test_close_with_no_record_prints_nothing(self):
        proc = self.budget("close", str(self.run_folder), "budget")
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_show_prints_the_stop_the_final_spend_and_how_to_resume(self):
        self.run_at(22.55)
        self.check()
        self.budget("close", str(self.run_folder), "budget")
        proc = self.budget("show", str(self.run_folder))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        spent = self.record()["spent_usd"]
        self.assertIn("stopped, reason: budget", proc.stdout)
        self.assertIn(f"Spent: ${spent:.2f} of $25.00", proc.stdout)
        self.assertIn("final", proc.stdout)
        # an amount over the spend divided by the warning point (0.9)
        amount = int(re.search(r"--budget (\d+)", proc.stdout).group(1))
        self.assertGreater(amount * 0.9, spent)
        self.assertLessEqual((amount - 1) * 0.9, spent)
        self.assertNotIn("Estimate:", proc.stdout)
        self.assertNotIn("Stale:", proc.stdout)

    def test_show_flags_an_estimate_a_stale_figure_and_a_budget_that_was_not_enforced(self):
        self.run_at(0, entries=[*invoke(0), turn(1, model="gpt-unpriced-9")])
        self.check()
        out = self.budget("show", str(self.run_folder)).stdout
        self.assertIn("Estimate: gpt-unpriced-9", out)
        (self.home / ".claude").rename(self.home / ".claude-gone")
        self.check()
        self.assertIn("Stale:", self.budget("show", str(self.run_folder)).stdout)
        other = self.tmp / "cursor-run"
        self.budget("start", str(other), "--skill", SKILL, "--budget", "5", "--tool", "cursor")
        out = self.budget("show", str(other)).stdout
        self.assertIn("Not enforced: cursor reports no tokens", out)

    def test_show_with_no_record_prints_nothing(self):
        proc = self.budget("show", str(self.run_folder))
        self.assertEqual((proc.returncode, proc.stdout, proc.stderr), (0, "", ""))

    def test_show_measures_nothing(self):
        self.run_at(22.55)
        before = (self.run_folder / "budget.json").read_bytes()
        self.budget("show", str(self.run_folder))
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), before)


class Resume(PolicyBase):
    def stopped(self, usd=23.5, budget="25"):
        self.run_at(usd, budget)
        self.check()
        self.assertEqual(self.budget("close", str(self.run_folder), "budget").returncode, 0)

    def test_a_new_budget_beats_the_recorded_flag_which_beats_the_setting(self):
        os.environ["DOTAGENTS_BUDGET_USD"] = "9"
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25").returncode, 0)
        # the recorded flag, though the Setting now says 9
        self.assertEqual(self.start().returncode, 0)
        self.assertEqual((self.record()["budget_usd"], self.record()["source"]), (25, "flag"))
        self.assertEqual(self.start("--budget", "40").returncode, 0)
        self.assertEqual(self.record()["budget_usd"], 40)

    def test_a_budget_that_came_from_a_setting_is_read_again_and_an_unset_one_turns_the_budget_off(self):
        self.in_session("s1")
        repo_settings = self.repo / ".agents"
        repo_settings.mkdir()
        (repo_settings / "settings.json").write_text(json.dumps({"budget_usd": 7}), encoding="utf-8")
        self.assertEqual(self.start().returncode, 0)
        (repo_settings / "settings.json").write_text(json.dumps({"budget_usd": 8}), encoding="utf-8")
        self.assertEqual(self.start().returncode, 0)
        self.assertEqual(self.record()["budget_usd"], 8)
        (repo_settings / "settings.json").unlink()
        proc = self.start()
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget off\n"))
        self.assertIsNone(self.record()["budget_usd"])
        self.assertEqual(self.record()["phase"], "open")
        proc = self.check()
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget off\n"))

    def test_with_a_budget_over_the_spend_it_opens_a_new_stretch_sets_the_phase_and_can_warn_once_more(self):
        self.stopped()
        stopped = self.record()
        self.in_session("s2", [*invoke(40), turn(41)])
        proc = self.start("--budget", "26")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = self.record()
        self.assertEqual([s["session"] for s in record["stretches"]], ["s1", "s2"])
        self.assertIsNone(record["stretches"][-1]["to"])
        self.assertEqual(record["phase"], "winding")  # $23.5 and a little is over 90% of $26
        self.assertEqual(record["stops"], stopped["stops"])
        self.assertEqual(record["warnings"], stopped["warnings"])
        first = self.check()
        self.assertEqual(first.returncode, 3, first.stderr)
        self.assertTrue(first.stdout.startswith("Budget:"), first.stdout)
        self.assertEqual(len(self.record()["warnings"]), 2)
        self.assertEqual(self.record()["warnings"][1]["budget_usd"], 26)
        self.assertNotIn("Budget:", self.check().stdout)

    def test_a_resume_with_room_below_the_new_warning_point_is_open(self):
        self.stopped()
        self.in_session("s2", [*invoke(40), turn(41)])
        self.assertEqual(self.start("--budget", "100").returncode, 0)
        record = self.record()
        self.assertEqual(record["phase"], "open")
        self.assertEqual(self.check().returncode, 0)

    def test_at_the_same_or_a_lower_budget_the_run_stays_stopped_exit_4_and_says_what_would_resume_it(self):
        self.stopped()
        saved = (self.run_folder / "budget.json").read_bytes()
        spent = self.record()["spent_usd"]
        for budget in ("25", "10"):
            proc = self.start("--budget", budget)
            self.assertEqual(proc.returncode, 4, proc.stderr)
            self.assertIn(f"${spent:.2f}", proc.stdout)
            self.assertRegex(proc.stdout, r"--budget \d+")
        self.assertEqual((self.run_folder / "budget.json").read_bytes(), saved)
        proc = self.check()
        self.assertEqual(proc.returncode, 4)
        self.assertIn("--budget", proc.stdout)
        self.assertEqual(self.record()["phase"], "stopped")

    def test_a_run_whose_budget_was_turned_off_resumes_at_a_low_budget_without_a_crash_and_at_a_high_one(self):
        (self.repo / ".agents").mkdir()
        settings = self.repo / ".agents" / "settings.json"
        settings.write_text(json.dumps({"budget_usd": 25}), encoding="utf-8")
        self.in_session("s1", [*invoke(0), turn(1)])
        self.assertEqual(self.start().returncode, 0)
        self.remote_run("agent-10", {"total_cost_usd": 10, "harness": "claude"})
        self.check()
        settings.unlink()
        self.assertEqual(self.start().stdout, "OK budget off\n")
        proc = self.start("--budget", "5")
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        self.assertIn("of $5.00", proc.stdout)
        self.assertRegex(proc.stdout, r"--budget \d+")
        proc = self.check()
        self.assertEqual((proc.returncode, "Traceback" in proc.stderr), (4, False), proc.stderr)
        proc = self.budget("show", str(self.run_folder))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("of $5.00", proc.stdout)
        proc = self.start("--budget", "40")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((self.record()["budget_usd"], self.record()["phase"]), (40, "open"))

    def test_a_run_already_over_the_new_budget_that_never_closed_is_spent_at_start(self):
        self.run_at(22.55)
        proc = self.start("--budget", "20")
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertEqual(self.record()["phase"], "spent")

    def test_a_resuming_start_records_the_repo_and_cwd_it_runs_from_and_returned_remote_runs_are_still_found(self):
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True,
                       env={**os.environ, **env})
        tree = self.tmp / "tree"
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", str(tree)], check=True)
        self.in_session("s1")
        self.assertEqual(self.start("--budget", "25", cwd=tree).returncode, 0)
        self.assertEqual(self.record()["repo"], str(tree))
        self.assertEqual(self.check(cwd=tree).returncode, 0)
        self.assertEqual(self.budget("close", str(self.run_folder), "budget", cwd=tree).returncode, 0)
        subprocess.run(["git", "-C", str(self.repo), "worktree", "remove", "--force", str(tree)], check=True)
        self.in_session("s2", [*invoke(40), turn(41)])
        proc = self.start("--budget", "100")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        record = self.record()
        self.assertEqual((record["repo"], record["cwd"]), (str(self.repo), str(self.repo)))
        self.remote_run("agent-50", {"total_cost_usd": 50, "harness": "claude"})
        proc = self.check()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertGreaterEqual(self.record()["spent_usd"], 50)

    def test_when_the_recorded_repo_cannot_be_read_check_keeps_the_last_figure_and_sets_stale(self):
        self.run_at(5)
        self.check()
        record = self.record()
        before = record["spent_usd"]
        record["repo"] = str(self.tmp / "gone")
        (self.run_folder / "budget.json").write_text(json.dumps(record), encoding="utf-8")
        self.remote_run("agent-50", {"total_cost_usd": 50, "harness": "claude"})
        proc = self.check()
        self.assertIn("stale:", proc.stdout)
        after = self.record()
        self.assertEqual(after["spent_usd"], before)
        self.assertTrue(after["stale"])
        self.assertIn(f"spent=${before:.2f}", proc.stdout)


class Folder(Base):
    def home_run(self, name, skill=SKILL):
        return self.home / ".agents" / "runs" / "repo" / f"{skill}-{name}"

    def test_without_a_run_the_folder_is_under_the_agents_runs_of_the_main_checkout_and_is_printed(self):
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "gh-1", "--budget", "5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('gh-1')}")
        self.assertTrue((self.home_run("gh-1") / "budget.json").is_file())

    def test_from_a_linked_worktree_the_repo_folder_is_still_the_main_checkouts(self):
        env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
               "GIT_COMMITTER_EMAIL": "t@t"}
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "x"], check=True,
                       env={**os.environ, **env})
        tree = self.tmp / "other-name"
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", str(tree)], check=True)
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "n", "--budget", "5", cwd=tree)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('n')}")

    def test_with_no_budget_it_makes_no_folder(self):
        proc = self.budget("start", "--skill", SKILL, "--name", "n", "--tool", "claude")
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget off\n"))
        self.assertFalse((self.home / ".agents").exists())

    def test_without_a_run_or_a_name_it_exits_2(self):
        self.assertEqual(self.budget("start", "--skill", SKILL, "--budget", "5", "--tool", "claude").returncode, 2)

    def stop_run(self, name, spent, age, budget=10):
        folder = self.home_run(name)
        folder.mkdir(parents=True)
        record = {"schema": "skill-budget/v1", "skill": SKILL, "repo": str(self.repo), "cwd": str(self.repo), "tool": "claude",
                  "budget_usd": budget, "warn_at": 0.9, "source": "flag", "enforced": True, "why": None, "phase": "stopped",
                  "stretches": [], "remote": {}, "spent_usd": spent, "estimated": False, "unpriced": [],
                  "measured": None, "stale": None, "warnings": [], "stops": []}
        (folder / "budget.json").write_text(json.dumps(record), encoding="utf-8")
        os.utime(folder / "budget.json", (age, age))
        return folder

    def test_a_new_name_resumes_the_newest_stopped_run_of_the_skill_that_spent_less_than_the_budget(self):
        self.stop_run("2026-12-01", 9, 1000)
        newest = self.stop_run("2026-12-02", 8, 2000)
        self.stop_run("2026-12-03", 30, 3000)  # spent more than the budget
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-05", "--budget", "20")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={newest}")
        self.assertEqual(json.loads((newest / "budget.json").read_text(encoding="utf-8"))["budget_usd"], 20)
        self.assertFalse(self.home_run("2026-12-05").exists())

    def set_setting(self, value):
        (self.repo / ".agents").mkdir(exist_ok=True)
        (self.repo / ".agents" / "settings.json").write_text(json.dumps({"budget_usd": value}), encoding="utf-8")

    def test_a_stopped_run_the_budget_would_not_reopen_is_not_resumed_and_a_new_run_starts(self):
        self.set_setting(25)
        self.stop_run("2026-12-01", 23, 1000, budget=25)
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-02")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('2026-12-02')}")
        self.assertEqual(json.loads((self.home_run("2026-12-02") / "budget.json").read_text(encoding="utf-8"))["spent_usd"], 0)
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-03", "--budget", "40")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('2026-12-01')}")

    def test_a_new_name_skips_an_earlier_stopped_run_recorded_for_another_tool(self):
        other = self.stop_run("2026-12-01", 23, 1000, budget=25)
        rec = json.loads((other / "budget.json").read_text(encoding="utf-8"))
        rec["tool"] = "codex"
        (other / "budget.json").write_text(json.dumps(rec), encoding="utf-8")
        before = (other / "budget.json").read_text(encoding="utf-8")
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-02", "--budget", "40")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('2026-12-02')}")
        self.assertEqual((other / "budget.json").read_text(encoding="utf-8"), before)
        older = self.stop_run("2026-11-20", 9, 500, budget=25)
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-03", "--budget", "40")
        self.assertEqual(proc.stdout.splitlines()[0], f"run={older}")

    def test_the_stopped_line_shows_cents_and_suggests_a_budget_over_the_exact_spend(self):
        self.stop_run("2026-12-01", 23.0032, 1000, budget=20)
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-01", "--budget", "20")
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertIn("$23.00 of $20.00", proc.stdout)
        self.assertNotIn("23.0032", proc.stdout)
        self.assertIn("over $23.01", proc.stdout)
        suggested = int(re.search(r"--budget (\d+)", proc.stdout).group(1))
        self.assertGreater(0.9 * suggested, 23.0032)

    def test_with_nothing_to_resume_a_new_name_makes_a_new_run(self):
        self.stop_run("2026-12-01", 30, 1000)
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "2026-12-05", "--budget", "20")
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('2026-12-05')}")

    def test_a_pr_named_run_resumes_only_the_same_pr(self):
        same = self.stop_run("pr-12-2026-12-01", 5, 1000)
        self.stop_run("pr-13-2026-12-02", 5, 2000)
        self.in_session("s1")
        proc = self.budget("start", "--skill", SKILL, "--name", "pr-12-2026-12-09", "--budget", "20")
        self.assertEqual(proc.stdout.splitlines()[0], f"run={same}")
        proc = self.budget("start", "--skill", SKILL, "--name", "pr-14", "--budget", "20")
        self.assertEqual(proc.stdout.splitlines()[0], f"run={self.home_run('pr-14')}")


class Nesting(Base):
    def outer(self, session="s1"):
        self.in_session(session, [*invoke(0), turn(1)])
        self.assertEqual(self.start("--budget", "25").returncode, 0)

    def test_a_skill_loaded_inside_a_budgeted_run_prints_inner_and_writes_nothing(self):
        self.outer()
        inner = self.tmp / "runs" / "inner"
        proc = self.budget("start", str(inner), "--skill", "review-pr", "--budget", "5")
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget inner of=build-epic\n"))
        self.assertFalse(inner.exists())
        self.assertEqual(self.pointer("s1"), {"runs": [str(self.run_folder)]})

    def test_a_loaded_skill_with_no_budget_of_its_own_still_prints_inner_and_writes_nothing(self):
        self.outer()
        inner = self.tmp / "runs" / "inner"
        proc = self.budget("start", str(inner), "--skill", "review-pr")
        self.assertEqual((proc.returncode, proc.stdout), (0, "OK budget inner of=build-epic\n"), proc.stderr)
        self.assertFalse(inner.exists())

    def test_a_leftover_live_record_of_a_skill_the_session_is_no_longer_in_does_not_count(self):
        self.outer()
        # the session moved on: another skill was typed, so the session is in review-pr, not build-epic
        self.in_session("s1", [*invoke(0), turn(1), *invoke(20), turn(21)])
        self.session("s1", [*invoke(0), turn(1), *invoke(20, "review-pr"), turn(21)])
        inner = self.tmp / "runs" / "inner"
        proc = self.budget("start", str(inner), "--skill", "review-pr", "--budget", "5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith("OK budget $5"), proc.stdout)
        self.assertTrue((inner / "budget.json").is_file())

    def test_a_stopped_outer_record_does_not_count(self):
        self.outer()
        self.assertEqual(self.budget("close", str(self.run_folder), "done").returncode, 0)
        inner = self.tmp / "runs" / "inner"
        proc = self.budget("start", str(inner), "--skill", "review-pr", "--budget", "5")
        self.assertTrue(proc.stdout.startswith("OK budget $5"), proc.stdout)


if __name__ == "__main__":
    unittest.main()


class Matrix(PolicyBase):
    """Review findings of 03-01 at 0d09b78: exit code, phase and printed line agree."""

    def hide_log(self):
        (self.home / ".claude").rename(self.home / ".claude-gone")

    def test_a_spent_run_whose_log_cannot_be_read_stays_spent_at_a_lower_budget_and_goes_on_at_a_higher_one(self):
        self.run_at(30)
        self.assertEqual(self.check().returncode, 4)
        self.hide_log()
        proc = self.start("--budget", "10")
        self.assertEqual(proc.returncode, 4, proc.stderr)
        record = self.record()
        self.assertEqual((record["phase"], record["budget_usd"]), ("spent", 10))
        self.assertTrue(record["stale"])
        self.assertGreaterEqual(record["spent_usd"], 30)
        proc = self.start("--budget", "40")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("stale", proc.stdout)
        self.assertEqual(self.record()["phase"], "open")

    def test_the_stopped_line_names_the_budget_it_stopped_at_and_every_budget_it_accepts_resumes_the_run(self):
        self.run_at(23.5)
        self.check()
        self.budget("close", str(self.run_folder), "budget")
        proc = self.start("--budget", "24")
        self.assertEqual(proc.returncode, 4, proc.stderr)
        self.assertIn("over $25.00", proc.stdout)
        shown = self.budget("show", str(self.run_folder)).stdout
        self.assertIn("over $25.00", shown)
        suggested = int(re.search(r"--budget (\d+)", proc.stdout).group(1))
        self.assertEqual(int(re.search(r"--budget (\d+)", shown).group(1)), suggested)
        self.assertEqual(self.start("--budget", "25.01").returncode, 0)
        self.assertEqual(self.record()["phase"], "winding")
        self.budget("close", str(self.run_folder), "budget")
        self.assertEqual(self.start("--budget", str(suggested)).returncode, 0)
        self.assertEqual(self.record()["phase"], "open")

    def test_show_names_a_remote_run_with_no_cost_as_not_counted_beside_a_priced_stand_in(self):
        self.run_at(0, entries=[*invoke(0), turn(1, model="gpt-unpriced-9")])
        self.remote_run("agent-blank", {"harness": "claude"})
        self.check()
        out = self.budget("show", str(self.run_folder)).stdout
        self.assertIn("Estimate: gpt-unpriced-9 has no price and counts at the dearest priced model", out)
        self.assertRegex(out, r"Not counted: remote run 01-02 .*total may be low")
        self.assertNotIn("Estimate: gpt-unpriced-9, remote run", out)

    def test_show_names_only_the_uncounted_run_when_nothing_has_a_stand_in(self):
        self.run_at(0)
        self.remote_run("agent-blank", {"harness": "claude"})
        self.check()
        out = self.budget("show", str(self.run_folder)).stdout
        self.assertNotIn("Estimate:", out)
        self.assertIn("Not counted: remote run 01-02", out)

    def test_every_phase_with_the_spend_readable_or_not_and_each_budget_agrees_on_code_phase_and_line(self):
        # (spend, budget at start, then a start at a new budget) -> check/start exit code, phase, line fragment
        for usd, budget, closed, new, readable, code, phase, fragment in [
            (5, "25", None, "25", True, 0, "open", "counting"),
            (23, "25", None, "25", True, 0, "winding", "counting"),
            (30, "25", None, "25", True, 4, "spent", "stopped"),
            (30, "25", None, "20", True, 4, "spent", "stopped"),
            (30, "25", None, "40", True, 0, "open", "counting"),
            (30, "25", None, "20", False, 4, "spent", "stopped"),
            (30, "25", None, "40", False, 0, "open", "stale"),
            (23.5, "25", "budget", "24", True, 4, "stopped", "over $25.00"),
            (23.5, "25", "budget", "25", True, 4, "stopped", "over $25.00"),
            (23.5, "25", "budget", "40", True, 0, "open", "counting"),
            (23.5, "25", "budget", "40", False, 0, "open", "stale"),
            (23.5, "25", "budget", "24", False, 4, "stopped", "over $25.00"),
            (23.5, "25", "done", "40", True, 0, "open", "counting"),
        ]:
            with self.subTest(usd=usd, closed=closed, new=new, readable=readable):
                self.tearDown()
                self.setUp()
                self.run_at(usd, budget)
                self.check()
                if closed:
                    self.budget("close", str(self.run_folder), closed)
                if not readable:
                    self.hide_log()
                proc = self.start("--budget", new)
                self.assertEqual((proc.returncode, self.record()["phase"]), (code, phase), proc.stdout)
                self.assertIn(fragment, proc.stdout)
                self.assertEqual(self.check().returncode, {"open": 0, "winding": 3}.get(phase, 4))
                shown = self.budget("show", str(self.run_folder)).stdout
                self.assertIn(f"of ${float(new):.2f}" if phase != "stopped" else "of $25.00", shown)
