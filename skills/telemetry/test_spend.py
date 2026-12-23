"""Tests for spend.py: sessions of Claude Code, Codex, Pi and OpenCode in a throwaway HOME, and hand-written remote run
folders in a throwaway repo."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEND = HERE / "spend.py"
CLAUDE_FIXTURES = ROOT / "adapters" / "claude" / "telemetry" / "fixtures"
PRICING = json.loads((HERE / "pricing.json").read_text(encoding="utf-8"))

sys.path.insert(0, str(HERE))
import price  # noqa: E402
import report  # noqa: E402

SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")
HOME_ENV = ("XDG_DATA_HOME", "CODEX_HOME")
MODEL = "claude-opus-5-5"
OPUS = PRICING["models"][MODEL]


def usd(input_tokens=0, output=0, read=0, write5=0, write1=0, row=OPUS):
    return (input_tokens * row["input"] + output * row["output"] + read * row["cacheRead"]
            + write5 * row["cacheWrite5m"] + write1 * row["cacheWrite1h"]) / 1_000_000


def jsonl(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


def at(second, day="2026-12-14"):
    return f"{day}T10:{second // 60:02d}:{second % 60:02d}.000Z"


class Base(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in SESSION_ENV:
            os.environ.pop(name, None)
        for name in HOME_ENV:
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.home = self.tmp / "home"
        self.home.mkdir()
        os.environ["HOME"] = str(self.home)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.run_folder = self.tmp / "runs" / "epic"
        self.run_folder.mkdir(parents=True)

    def record(self, **fields):
        record = {"schema": "skill-budget/v1", "skill": "build-epic", "repo": str(self.repo), "cwd": str(self.repo),
                  "tool": "claude", "budget_usd": 25, "stretches": [], "remote": {}}
        record.update(fields)
        path = self.run_folder / "budget.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        return path

    def spend(self, path=None, *args):
        proc = subprocess.run([sys.executable, "-I", str(SPEND), str(path or self.run_folder / "budget.json"), *args],
                              capture_output=True, encoding="utf-8", env=dict(os.environ), cwd=str(self.tmp))
        return proc

    def ok(self, path=None):
        proc = self.spend(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    # Remote runs, as remote-agent leaves them in <common git dir>/remote-agent/<run>/.
    def remote_run(self, run, name="01-02", for_run=None, result=None, pid=None, state="done", pid_start=None):
        folder = self.repo / ".git" / "remote-agent" / run
        folder.mkdir(parents=True)
        info = {"run": run, "name": name, "state": state, "pid": pid if pid is not None else 2 ** 22 + 12345}
        if pid_start is not None:
            info["pid_start"] = pid_start
        if for_run is not False:
            info["for_run"] = str(for_run or self.run_folder)
        (folder / "run.json").write_text(json.dumps(info), encoding="utf-8")
        if result is not None:
            (folder / "result.json").write_text(json.dumps({"run": run, "name": name, **result}), encoding="utf-8")
        return folder


def turn(second, model=MODEL, out=100, read=1000, write=200, day="2026-12-14"):
    return {"type": "assistant", "timestamp": at(second, day), "requestId": f"q{second}", "message": {
        "id": f"msg_{second}", "model": model, "role": "assistant", "content": [{"type": "text", "text": "ok"}],
        "usage": {"input_tokens": 10, "output_tokens": out, "cache_read_input_tokens": read,
                  "cache_creation_input_tokens": write,
                  "cache_creation": {"ephemeral_5m_input_tokens": write, "ephemeral_1h_input_tokens": 0}}}}


def human(second, text="hi", day="2026-12-14"):
    return {"type": "user", "timestamp": at(second, day), "message": {"role": "user", "content": text}}


def turn_usd(out=100, read=1000, write=200):
    return usd(10, out, read, write)


class Claude(Base):
    def session(self, name, entries):
        project = re_project(self.repo)
        path = self.home / ".claude" / "projects" / project / f"{name}.jsonl"
        jsonl(path, entries)
        return path

    def test_a_stretch_totals_the_turns_in_its_window(self):
        self.session("s1", [human(0), turn(1), turn(10), turn(20)])
        self.record(stretches=[{"session": "s1", "from": at(5), "to": None}])
        found = self.ok()
        self.assertAlmostEqual(found["spent_usd"], 2 * turn_usd(), places=6)
        self.assertAlmostEqual(found["orchestrator_usd"], 2 * turn_usd(), places=6)
        self.assertEqual((found["subagents_usd"], found["remote_usd"], found["estimated"], found["unpriced"]),
                         (0, 0, False, []))

    def test_subagents_started_in_the_window_count_whole_in_their_own_share(self):
        entries = [human(0), turn(1), {"type": "assistant", "timestamp": at(5), "requestId": "qa", "message": {
            "id": "msg_a", "model": MODEL, "role": "assistant", "usage": {
                "input_tokens": 0, "output_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
            "content": [{"type": "tool_use", "id": "call1", "name": "Agent", "input": {"description": "implement: 01"}}]}}]
        path = self.session("s1", entries)
        agents = path.with_suffix("") / "subagents"
        agents.mkdir(parents=True)
        (agents / "agent-a1.meta.json").write_text(json.dumps(
            {"toolUseId": "call1", "description": "implement: 01", "agentType": "general-purpose"}))
        jsonl(agents / "agent-a1.jsonl", [human(6), turn(7, out=1000, read=0, write=0)])
        self.record(stretches=[{"session": "s1", "from": at(0), "to": None}])
        found = self.ok()
        self.assertAlmostEqual(found["subagents_usd"], usd(10, 1000), places=6)
        self.assertAlmostEqual(found["orchestrator_usd"], turn_usd() + usd(0, 10), places=6)
        self.assertAlmostEqual(found["spent_usd"], found["subagents_usd"] + found["orchestrator_usd"], places=6)

    def test_two_stretches_of_one_session_do_not_count_a_turn_twice(self):
        self.session("s1", [human(0), turn(1), turn(10), turn(20)])
        self.record(stretches=[{"session": "s1", "from": at(0), "to": at(10)},
                               {"session": "s1", "from": at(10), "to": None}])
        self.assertAlmostEqual(self.ok()["spent_usd"], 3 * turn_usd(), places=6)
        self.record(stretches=[{"session": "s1", "from": at(0), "to": at(15)},
                               {"session": "s1", "from": at(5), "to": at(25)}])
        self.assertAlmostEqual(self.ok()["spent_usd"], 3 * turn_usd(), places=6)

    def test_stretches_of_two_sessions_add_up(self):
        self.session("s1", [human(0), turn(1)])
        self.session("s2", [human(0), turn(1), turn(2)])
        self.record(stretches=[{"session": "s1", "from": at(0), "to": at(3)},
                               {"session": "s2", "from": at(0), "to": None}])
        self.assertAlmostEqual(self.ok()["spent_usd"], 3 * turn_usd(), places=6)

    def test_a_finished_session_matches_the_saved_runs_span_priced_by_report_within_a_cent(self):
        for name in ("spans", "run-twice"):
            with self.subTest(fixture=name):
                text = (CLAUDE_FIXTURES / f"{name}.jsonl").read_text(encoding="utf-8")
                self.session(name, [json.loads(line) for line in text.splitlines()])
                saved = subprocess.run(
                    [sys.executable, "-I", str(ROOT / "adapters/claude/telemetry/extract.py"), "--whole",
                     "--session", name, "--cwd", str(self.repo)],
                    capture_output=True, encoding="utf-8", env=dict(os.environ))
                self.assertEqual(saved.returncode, 0, saved.stderr)
                span = json.loads(saved.stdout)["spans"][1]
                self.assertNotIn(None, [report.cost(span["tokensByModel"], PRICING)])
                self.record(stretches=[{"session": name, "from": span["start"], "to": span["end"]}])
                expected = report.cost(span["tokensByModel"], PRICING)
                self.assertAlmostEqual(self.ok()["spent_usd"], expected, delta=0.01)

    def test_a_model_with_no_price_counts_at_the_dearest_priced_model_of_the_whole_run(self):
        # s1 holds only the unpriced model; the dearest priced model is in s2: the price is chosen over both.
        cheap, dear = "claude-haiku-5-5", "claude-fable-5"
        self.assertIn(dear, PRICING["models"])
        self.session("s1", [human(0), turn(1, model="gpt-x", out=1000, read=0, write=0)])
        self.session("s2", [human(0), turn(1, model=cheap), turn(2, model=dear)])
        self.record(stretches=[{"session": "s1", "from": at(0), "to": None},
                               {"session": "s2", "from": at(0), "to": None}])
        found = self.ok()
        rows = [PRICING["models"][m] for m in (cheap, dear) if m in PRICING["models"]]
        stand_in = max(usd(10, 1000, 0, 0, row=row) for row in rows)
        priced = sum(usd(10, 100, 1000, 200, row=PRICING["models"][m]) for m in (cheap, dear) if m in PRICING["models"])
        self.assertAlmostEqual(found["spent_usd"], priced + stand_in, places=6)
        self.assertTrue(found["estimated"])
        self.assertEqual([u["what"] for u in found["unpriced"]], ["gpt-x"])
        self.assertAlmostEqual(found["unpriced"][0]["usd"], stand_in, places=6)

    def test_the_dearest_priced_model_is_chosen_across_the_orchestrator_and_the_remote_runs(self):
        dear = min((m for m in PRICING["models"] if price.match(m, PRICING)),
                   key=lambda m: usd(10, 1000, row=PRICING["models"][m]))
        self.session("s1", [human(0), turn(1, model="gpt-x", out=1000, read=0, write=0)])
        self.remote_run("agent-1", result={"total_cost_usd": None, "harness": "pi", "model": dear,
                                           "usage": {"input": 5, "output": 5, "cacheRead": 0, "cacheWrite": 0}})
        self.record(stretches=[{"session": "s1", "from": at(0), "to": None}])
        found = self.ok()
        row = PRICING["models"][dear]
        self.assertAlmostEqual(found["orchestrator_usd"], usd(10, 1000, row=row), places=6)
        self.assertAlmostEqual(found["remote_usd"], usd(5, 5, row=row), places=6)

    def test_one_unpriced_model_is_listed_once_across_the_orchestrator_subagents_and_remote_runs(self):
        self.session("s1", [human(0), turn(1, model="gpt-x", out=1000, read=0, write=0)])
        self.remote_run("agent-1", result={"total_cost_usd": None, "harness": "pi", "model": "gpt-x",
                                           "usage": {"input": 5, "output": 5, "cacheRead": 0, "cacheWrite": 0}})
        self.remote_run("agent-2", name="01-03", result={"total_cost_usd": None, "harness": "pi", "model": "gpt-x",
                                                         "usage": {"input": 7, "output": 7}})
        self.record(stretches=[{"session": "s1", "from": at(0), "to": None}])
        found = self.ok()
        self.assertEqual([u["what"] for u in found["unpriced"]], ["gpt-x"])
        self.assertAlmostEqual(found["unpriced"][0]["usd"],
                               found["orchestrator_usd"] + found["remote_usd"], places=6)

    def test_a_missing_session_log_exits_1_naming_the_session(self):
        self.record(stretches=[{"session": "no-such-session", "from": at(0), "to": None}])
        proc = self.spend()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("no-such-session", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_an_extractor_that_fails_exits_1_naming_the_session(self):
        self.session("s1", [human(0), turn(1)])
        self.record(stretches=[{"session": "s1", "from": "not a time", "to": None}])
        proc = self.spend()
        self.assertEqual(proc.returncode, 1)
        self.assertIn("s1", proc.stderr)
        self.assertEqual(proc.stdout, "")

    def test_with_no_stretch_and_no_remote_run_nothing_is_spent(self):
        self.record()
        self.assertEqual(self.ok()["spent_usd"], 0)

    def test_session_now_passes_on_the_extractors_now_report(self):
        self.session("s1", [human(0), turn(1)])
        os.environ["CLAUDE_CODE_SESSION_ID"] = "s1"
        proc = subprocess.run([sys.executable, "-I", str(SPEND), "--session-now", "--tool", "claude", "--cwd",
                               str(self.repo), "--skill", "build-epic"], capture_output=True, encoding="utf-8",
                              env=dict(os.environ))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        found = json.loads(proc.stdout)
        self.assertEqual((found["sessionId"], found["start"]), ("s1", at(0)))

    def test_it_writes_nothing(self):
        self.session("s1", [human(0), turn(1)])
        path = self.record(stretches=[{"session": "s1", "from": at(0), "to": None}])
        before = path.read_bytes()
        self.remote_run("agent-1", result={"total_cost_usd": 1.0, "harness": "claude"})
        self.ok()
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.run_folder.iterdir()), ["budget.json"])


def re_project(path):
    import re
    return re.sub(r"[^A-Za-z0-9-]", "-", str(Path(path).resolve()))


class Remote(Base):
    def test_a_remote_run_counts_at_its_result_cost_when_it_is_for_this_run(self):
        self.remote_run("agent-1", result={"total_cost_usd": 1.25, "harness": "claude", "model": MODEL})
        self.remote_run("agent-2", name="02-01", result={"total_cost_usd": 0.5, "harness": "pi"})
        self.record()
        found = self.ok()
        self.assertAlmostEqual(found["remote_usd"], 1.75)
        self.assertAlmostEqual(found["spent_usd"], 1.75)
        self.assertEqual(found["remote"]["agent-1"], {"name": "01-02", "usd": 1.25, "basis": "result"})

    def test_a_remote_run_for_another_run_or_for_none_is_left_out(self):
        self.remote_run("agent-1", result={"total_cost_usd": 1.0}, for_run=self.tmp / "runs" / "other")
        self.remote_run("agent-2", result={"total_cost_usd": 2.0}, for_run=False)
        self.record()
        self.assertEqual(self.ok()["remote"], {})

    def test_a_remote_run_with_no_cost_but_tokens_is_priced_from_its_tokens(self):
        cases = {
            "codex": ({"input_tokens": 3000, "cached_input_tokens": 1000, "output_tokens": 200},
                      usd(2000, 200, 1000)),
            "claude": ({"input_tokens": 10, "output_tokens": 100, "cache_read_input_tokens": 1000,
                        "cache_creation_input_tokens": 200,
                        "cache_creation": {"ephemeral_5m_input_tokens": 50, "ephemeral_1h_input_tokens": 150}},
                       usd(10, 100, 1000, 50, 150)),
            "pi": ({"input": 10, "output": 100, "cacheRead": 1000, "cacheWrite": 200, "totalTokens": 1310},
                   usd(10, 100, 1000, 200)),
            "opencode": ({"input": 10, "output": 90, "reasoning": 10, "cache": {"read": 1000, "write": 200}},
                         usd(10, 100, 1000, 200)),
        }
        for harness, (usage, expected) in cases.items():
            with self.subTest(harness=harness):
                shutil.rmtree(self.repo / ".git" / "remote-agent", ignore_errors=True)
                self.remote_run("agent-1", result={"total_cost_usd": None, "usage": usage, "model": MODEL,
                                                   "harness": harness})
                self.record()
                found = self.ok()
                self.assertAlmostEqual(found["remote_usd"], expected, places=6)
                self.assertEqual(found["remote"]["agent-1"]["basis"], "tokens")
                self.assertFalse(found["estimated"])

    def test_a_remote_run_whose_model_has_no_price_counts_at_the_dearest_priced_model_and_is_flagged(self):
        self.remote_run("agent-1", result={"total_cost_usd": None, "harness": "codex", "model": "gpt-x",
                                           "usage": {"input_tokens": 1000, "cached_input_tokens": 0,
                                                     "output_tokens": 100}})
        self.record()
        found = self.ok()
        dearest = max(usd(1000, 100, row=row) for row in PRICING["models"].values())
        self.assertAlmostEqual(found["remote_usd"], dearest, places=6)
        self.assertTrue(found["estimated"])
        self.assertEqual(found["remote"]["agent-1"]["basis"], "estimate")
        self.assertEqual([u["what"] for u in found["unpriced"]], ["gpt-x"])

    def test_a_codex_remote_run_prices_its_cache_write_tokens_as_the_extractor_does(self):
        self.remote_run("agent-1", result={"total_cost_usd": None, "harness": "codex", "model": MODEL,
                                           "usage": {"input_tokens": 100, "cached_input_tokens": 0,
                                                     "cache_write_input_tokens": 500, "output_tokens": 1}})
        self.record()
        self.assertAlmostEqual(self.ok()["remote_usd"], usd(100, 1, 0, 500), places=6)

    def test_a_remote_cost_of_zero_with_tokens_is_priced_from_its_tokens(self):
        usage = {"input": 10, "output": 100, "cacheRead": 1000, "cacheWrite": 200}
        self.remote_run("agent-1", result={"total_cost_usd": 0, "harness": "pi", "model": MODEL, "usage": usage})
        self.remote_run("agent-2", name="01-03", result={"total_cost_usd": 0, "harness": "pi", "model": "gpt-x",
                                                         "usage": usage})
        self.record()
        found = self.ok()
        self.assertEqual(found["remote"]["agent-1"]["basis"], "tokens")
        self.assertAlmostEqual(found["remote"]["agent-1"]["usd"], usd(10, 100, 1000, 200), places=6)
        self.assertEqual(found["remote"]["agent-2"]["basis"], "estimate")
        self.assertEqual([u["what"] for u in found["unpriced"]], ["gpt-x"])

    def test_a_remote_cost_of_zero_with_no_tokens_stays_zero_and_unflagged(self):
        self.remote_run("agent-1", result={"total_cost_usd": 0, "harness": "pi", "model": MODEL, "usage": None})
        self.remote_run("agent-2", name="01-03", result={"total_cost_usd": 0, "harness": "pi", "model": MODEL,
                                                         "usage": {"input": 0, "output": 0}})
        self.record()
        found = self.ok()
        self.assertEqual((found["spent_usd"], found["estimated"], found["unpriced"]), (0, False, []))
        self.assertEqual(found["remote"]["agent-1"], {"name": "01-02", "usd": 0, "basis": "result"})

    def test_a_remote_cost_above_zero_is_used_as_it_is_even_with_tokens(self):
        self.remote_run("agent-1", result={"total_cost_usd": 0.7, "harness": "pi", "model": MODEL,
                                           "usage": {"input": 10, "output": 100, "cacheRead": 0, "cacheWrite": 0}})
        self.record()
        found = self.ok()
        self.assertAlmostEqual(found["remote_usd"], 0.7)
        self.assertEqual(found["remote"]["agent-1"]["basis"], "result")

    def test_a_remote_run_with_neither_cost_nor_tokens_is_named_unpriced_with_no_amount(self):
        self.remote_run("agent-1", name="01-04", result={"total_cost_usd": None, "usage": None, "model": None,
                                                         "harness": "claude"})
        self.record()
        found = self.ok()
        self.assertEqual(found["spent_usd"], 0)
        self.assertTrue(found["estimated"])
        self.assertEqual(found["unpriced"], [{"what": "remote run 01-04", "usd": None}])
        self.assertEqual(found["remote"]["agent-1"], {"name": "01-04", "usd": None, "basis": "unknown"})

    def test_a_remote_run_with_no_result_is_not_in_the_total_and_is_counted_apart(self):
        self.remote_run("agent-going", name="03-01", state="running", pid=os.getpid())
        self.remote_run("agent-dead", name="03-02", state="running")
        self.remote_run("agent-done", name="03-03", result={"total_cost_usd": 2.0})
        self.record()
        found = self.ok()
        self.assertEqual((found["remote_running"], found["remote_gone"]), (1, 1))
        self.assertAlmostEqual(found["spent_usd"], 2.0)
        self.assertEqual(found["unpriced"], [{"what": "remote run 03-02", "usd": None}])
        self.assertNotIn("agent-going", found["remote"])

    def test_a_remote_run_whose_folder_was_pruned_still_counts_at_the_recorded_figure(self):
        self.remote_run("agent-1", result={"total_cost_usd": 3.0})
        self.record(remote={"agent-1": {"name": "01-02", "usd": 0.4, "basis": "result"},
                            "agent-pruned": {"name": "01-03", "usd": 0.42, "basis": "result"},
                            "agent-pruned-unknown": {"name": "01-05", "usd": None, "basis": "unknown"}})
        found = self.ok()
        # The folder that is still there wins over the record; the pruned ones keep their figure.
        self.assertAlmostEqual(found["remote_usd"], 3.42)
        self.assertEqual(found["remote"]["agent-pruned"]["usd"], 0.42)
        self.assertEqual(found["unpriced"], [{"what": "remote run 01-05", "usd": None}])

    def test_a_pruned_run_recorded_as_an_estimate_flags_the_total_and_is_named_unpriced(self):
        self.record(remote={"agent-pruned": {"name": "01-03", "usd": 3.0, "basis": "estimate"},
                            "agent-r": {"name": "01-04", "usd": 1.0, "basis": "result"},
                            "agent-t": {"name": "01-05", "usd": 1.0, "basis": "tokens"}})
        found = self.ok()
        self.assertAlmostEqual(found["spent_usd"], 5.0)
        self.assertTrue(found["estimated"])
        self.assertEqual(found["unpriced"], [{"what": "remote run 01-03", "usd": 3.0}])

    def test_a_pruned_run_recorded_as_result_or_tokens_is_not_flagged(self):
        self.record(remote={"agent-r": {"name": "01-04", "usd": 1.0, "basis": "result"},
                            "agent-t": {"name": "01-05", "usd": 1.0, "basis": "tokens"}})
        found = self.ok()
        self.assertEqual((found["estimated"], found["unpriced"]), (False, []))

    def stub_ps(self, start):
        """A `ps` first on PATH that prints START for any pid (nothing when START is empty)."""
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        stub = bin_dir / "ps"
        stub.write_text(f"#!/bin/sh\n{'echo ' + repr(start) if start else 'exit 1'}\n", encoding="utf-8")
        stub.chmod(0o755)
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ['PATH']}"

    def test_a_live_pid_with_another_start_time_is_a_reused_pid_and_counts_as_gone(self):
        self.stub_ps("Tue Jan  2 03:04:05 2026")
        self.remote_run("agent-reused", name="03-04", state="running", pid=os.getpid(), pid_start="Mon Jan  1 00:00:00 1990")
        self.record()
        found = self.ok()
        self.assertEqual((found["remote_running"], found["remote_gone"]), (0, 1))
        self.assertEqual(found["unpriced"], [{"what": "remote run 03-04", "usd": None}])

    def test_a_live_pid_with_the_same_start_time_is_still_running(self):
        self.stub_ps("Tue Jan  2 03:04:05 2026")
        self.remote_run("agent-same", state="running", pid=os.getpid(), pid_start="Tue Jan  2  03:04:05 2026")
        self.record()
        found = self.ok()
        self.assertEqual((found["remote_running"], found["remote_gone"]), (1, 0))

    def test_with_no_usable_ps_the_pid_alone_decides(self):
        self.stub_ps("")
        self.remote_run("agent-nops", state="running", pid=os.getpid(), pid_start="Mon Jan  1 00:00:00 1990")
        self.record()
        self.assertEqual(self.ok()["remote_running"], 1)

    def test_a_null_pid_start_falls_back_to_the_pid_alone(self):
        self.remote_run("agent-null", state="running", pid=os.getpid())
        info = self.repo / ".git" / "remote-agent" / "agent-null" / "run.json"
        data = json.loads(info.read_text())
        data["pid_start"] = None
        info.write_text(json.dumps(data))
        self.record()
        self.assertEqual(self.ok()["remote_running"], 1)

    def test_a_run_whose_result_is_gone_counts_at_the_recorded_figure(self):
        self.remote_run("agent-1", name="01-02")
        self.record(remote={"agent-1": {"name": "01-02", "usd": 0.7, "basis": "result"}})
        found = self.ok()
        self.assertEqual((found["remote_gone"], found["unpriced"]), (1, []))
        self.assertAlmostEqual(found["remote_usd"], 0.7)

    def test_a_run_folder_given_by_another_path_to_the_same_folder_matches(self):
        link = self.tmp / "link"
        link.symlink_to(self.run_folder)
        self.remote_run("agent-1", result={"total_cost_usd": 1.0}, for_run=link)
        self.record()
        self.assertAlmostEqual(self.ok()["remote_usd"], 1.0)

    def test_a_repo_with_no_git_dir_reads_the_record_alone(self):
        self.record(repo=str(self.tmp / "nowhere"), remote={"agent-1": {"name": "01-02", "usd": 0.5, "basis": "result"}})
        self.assertAlmostEqual(self.ok()["spent_usd"], 0.5)


class Tools(Base):
    """One session each of Codex, Pi and OpenCode: the total is the extractor's tokens at pricing.json's prices."""

    def test_codex(self):
        thread = "019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f"

        def line(second, kind, payload):
            return {"timestamp": at(second), "type": kind, "payload": payload}

        usage = {"input_tokens": 9000, "cached_input_tokens": 4000, "cache_write_input_tokens": 0,
                 "output_tokens": 200, "reasoning_output_tokens": 0, "total_tokens": 9200}
        record = line(5, "token_usage_record", {"thread_id": thread, "response_id": "r1", "model": MODEL,
                                                "usage": usage, "turn_token_usage": usage,
                                                "thread_token_usage": usage})
        path = self.home / ".codex" / "sessions" / "2026" / "12" / "14" / f"rollout-2026-12-14T10-00-00-{thread}.jsonl"
        jsonl(path, [line(0, "session_meta", {"id": thread, "timestamp": at(0), "cwd": str(self.repo),
                                              "history_mode": "paginated", "cli_version": "0.130.0"}),
                     line(1, "turn_context", {"cwd": str(self.repo), "model": MODEL}), record])
        self.record(tool="codex", stretches=[{"session": thread, "from": at(0), "to": None}])
        self.assertAlmostEqual(self.ok()["spent_usd"], usd(5000, 200, 4000), places=6)

    def test_pi(self):
        session = "01a266d8-076b-7468-8760-7f17e7d8f8a6"
        folder = self.home / ".pi" / "agent" / "sessions" / "--w--"
        usage = {"input": 10, "output": 5, "cacheRead": 100, "cacheWrite": 2}
        entries = [{"type": "session", "version": 3, "id": session, "timestamp": at(0), "cwd": "/w"},
                   {"type": "message", "timestamp": at(1), "message": {"role": "user", "content": "go"}},
                   {"type": "message", "timestamp": at(2), "message": {
                       "role": "assistant", "model": MODEL, "usage": usage, "content": [{"type": "text", "text": "ok"}]}}]
        jsonl(folder / f"2026-12-14T10-00-00-000Z_{session}.jsonl", entries)
        self.record(tool="pi", stretches=[{"session": session, "from": at(0), "to": None}])
        self.assertAlmostEqual(self.ok()["spent_usd"], usd(10, 5, 100, 2), places=6)

    def test_opencode(self):
        path = self.home / ".local" / "share" / "opencode" / "opencode.db"
        path.parent.mkdir(parents=True)
        conn = sqlite3.connect(path)
        conn.executescript("""
        create table session_v2 (id text primary key, project_id text not null, parent_id text, directory text not null,
          version text not null, agent text, time_created integer not null, time_updated integer not null);
        create table session_message (id text primary key, session_id text not null, type text not null,
          seq integer not null, time_created integer not null, time_updated integer not null, data text not null);
        create table session_part (message_id text not null, session_id text not null, ordinal integer not null,
          type text not null, call_id text, time_created integer not null, time_updated integer not null,
          data text not null);""")
        t0 = 1797079880000
        conn.execute("insert into session_v2 values ('ses_a', 'p', null, ?, '2.5.1', null, ?, ?)",
                     (str(self.repo), t0, t0))
        conn.execute("insert into session_message values ('m1', 'ses_a', 'user', 1, ?, ?, ?)",
                     (t0 + 1000, t0 + 1000, json.dumps({"time": {"created": t0 + 1000}, "text": "go", "files": []})))
        data = {"time": {"created": t0 + 2000}, "agent": "build", "model": {"id": MODEL, "providerID": "anthropic"},
                "content": [], "cost": 0,
                "tokens": {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 100, "write": 2}}}
        conn.execute("insert into session_message values ('m2', 'ses_a', 'assistant', 2, ?, ?, ?)",
                     (t0 + 2000, t0 + 2000, json.dumps(data)))
        conn.execute("insert into session_part values ('m2', 'ses_a', 0, 'text', null, ?, ?, ?)",
                     (t0 + 2000, t0 + 2000, json.dumps({"type": "text", "text": "ok"})))
        conn.commit()
        conn.close()
        self.record(tool="opencode", stretches=[{"session": "ses_a", "from": "2026-12-12T00:00:00.000Z", "to": None}])
        self.assertAlmostEqual(self.ok()["spent_usd"], usd(10, 5, 100, 2), places=6)

    def test_cursor_reports_that_it_holds_no_token_counts(self):
        folder = self.home / ".cursor" / "projects"
        session = "cur-1"
        import re
        path = folder / re.sub(r"[^A-Za-z0-9]", "-", str(self.repo.resolve())).strip("-") / "agent-transcripts" / session / f"{session}.jsonl"
        jsonl(path, [{"role": "user", "message": {"content": [{"type": "text", "text": "hi"}]}},
                     {"role": "assistant", "message": {"content": [{"type": "text", "text": "ok"}]}}])
        self.record(tool="cursor", stretches=[{"session": session, "from": at(0), "to": None}])
        proc = self.spend()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        found = json.loads(proc.stdout)
        self.assertEqual((found["tokens"], found["spent_usd"]), (False, 0))


class Fixture(unittest.TestCase):
    def test_the_example_record_is_a_full_budget_record_spend_reads(self):
        record = json.loads((HERE / "fixtures" / "budget.json").read_text(encoding="utf-8"))
        self.assertEqual(record["schema"], "skill-budget/v1")
        for key in ("skill", "repo", "cwd", "tool", "budget_usd", "warn_at", "source", "enforced", "why", "phase",
                    "stretches", "remote", "spent_usd", "estimated", "unpriced", "measured", "stale", "warnings",
                    "stops"):
            self.assertIn(key, record)
        self.assertTrue(all({"session", "from", "to"} <= set(s) for s in record["stretches"]))
        self.assertTrue(all({"name", "usd", "basis"} <= set(r) for r in record["remote"].values()))
        self.assertIn(record["tool"], ("claude", "codex", "pi", "opencode", "cursor"))


if __name__ == "__main__":
    unittest.main()
