import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from runs import run_date, saved_runs, skill_matches


def run(session, start, **extra):
    return {"schemaVersion": 3, "sessionId": session, "start": start, "spans": [], **extra}


def write(folder, name, content):
    folder.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content)
    (folder / name).write_text(text, encoding="utf-8")


class SavedRuns(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def ids(self, runs):
        return [(r["sessionId"], r.get("label")) for r in runs]

    def test_reads_the_machine_folder_and_the_repos_folder(self):
        home, repo = self.tmp / "home", self.tmp / "repo"
        write(home / ".agents" / "telemetry", "a.json", run("a", "2026-10-01T10:00:00.000Z"))
        write(repo / ".agents" / "telemetry", "b.json", run("b", "2026-10-02T10:00:00.000Z"))
        (repo / "sub").mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        cwd = os.getcwd()
        os.chdir(repo / "sub")
        self.addCleanup(os.chdir, cwd)
        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            runs, skipped = saved_runs()
        self.assertEqual(self.ids(runs), [("a", None), ("b", None)])
        self.assertEqual(skipped, 0)

    def test_given_folders_replace_the_default_ones(self):
        home = self.tmp / "home"
        write(home / ".agents" / "telemetry", "a.json", run("a", "2026-10-01T10:00:00.000Z"))
        write(self.tmp / "d1", "b.json", run("b", "2026-10-02T10:00:00.000Z"))
        write(self.tmp / "d2", "c.json", run("c", "2026-10-03T10:00:00.000Z"))
        with mock.patch.dict(os.environ, {"HOME": str(home), "USERPROFILE": str(home)}):
            runs, _ = saved_runs([self.tmp / "d1", self.tmp / "d2", self.tmp / "missing"])
        self.assertEqual(self.ids(runs), [("b", None), ("c", None)])

    def test_skips_and_counts_a_run_with_a_non_finite_number(self):
        folder = self.tmp / "d"
        span = {"skill": None, "wallClockSeconds": 1, "turns": 1, "toolCalls": 1, "tokensByModel": {}}
        write(folder, "good.json", run("a", "2026-10-01T10:00:00.000Z", spans=[span]))
        write(folder, "inf.json", json.dumps(run("b", "2026-10-01T10:00:00.000Z", spans=[span])).replace(
            '"wallClockSeconds": 1', '"wallClockSeconds": Infinity'))
        runs, skipped = saved_runs([folder])
        self.assertEqual((self.ids(runs), skipped), ([("a", None)], 1))

    def test_skips_and_counts_bad_json_and_runs_without_spans(self):
        folder = self.tmp / "d"
        write(folder, "good.json", run("a", "2026-10-01T10:00:00.000Z"))
        write(folder, "bad.json", '{"sessionId": "b", "spans": [')
        write(folder, "nospans.json", {"sessionId": "c", "start": "2026-10-01T10:00:00.000Z"})
        write(folder, "list.json", [1, 2])
        write(folder, "notes.txt", "not a run")
        runs, skipped = saved_runs([folder])
        self.assertEqual(self.ids(runs), [("a", None)])
        self.assertEqual(skipped, 3)

    def test_the_automatic_save_of_a_session_wins_over_a_manual_one(self):
        write(self.tmp / "home", "s.json", run("s", "2026-10-01T10:00:00.000Z", whole=True, label="auto"))
        write(self.tmp / "repo", "fix.json", run("s", "2026-10-01T09:00:00.000Z", label="manual"))
        runs, _ = saved_runs([self.tmp / "repo", self.tmp / "home"])
        self.assertEqual(self.ids(runs), [("s", "auto")])

    def test_every_manual_save_of_a_session_is_kept_as_its_own_run(self):
        folder = self.tmp / "d"
        write(folder, "late.json", run("s", "2026-10-01T11:00:00.000Z", label="late"))
        write(folder, "early.json", run("s", "2026-10-01T10:00:00.000Z", label="early"))
        write(folder, "zlate.json", run("s", "2026-10-01T12:00:00.000Z", label="later"))
        runs, _ = saved_runs([folder])
        self.assertEqual(self.ids(runs), [("s", "early"), ("s", "late"), ("s", "later")])

    def test_the_same_manual_save_found_twice_counts_once(self):
        folder = self.tmp / "d"
        write(folder, "a.json", run("s", "2026-10-01T10:00:00.000Z", end="2026-10-01T10:30:00.000Z", label="a"))
        write(self.tmp / "copy", "b.json", run("s", "2026-10-01T10:00:00.000Z", end="2026-10-01T10:30:00.000Z", label="a"))
        write(folder, "c.json", run("s", "2026-10-01T10:00:00.000Z", end="2026-10-01T11:00:00.000Z", label="c"))
        runs, _ = saved_runs([folder, folder, self.tmp / "copy"])
        self.assertEqual(self.ids(runs), [("s", "a"), ("s", "c")])

    def test_skips_and_counts_runs_compare_cannot_read(self):
        folder = self.tmp / "d"
        good = {"wallClockSeconds": 1, "turns": 1, "toolCalls": 1, "skill": None,
                "tokensByModel": {"m": {"input": 1, "output": 0, "cacheRead": 0,
                                        "cacheWrite5m": 0, "cacheWrite1h": 0}}}
        write(folder, "good.json", run("a", "2026-10-01T10:00:00.000Z", spans=[good]))
        bad = {
            "spans_not_list": {"sessionId": "x", "start": "2026-11-01T10:00:00Z", "spans": "oops"},
            "start_not_str": run("b", 5),
            "span_not_object": run("c", "2026-10-01T10:00:00.000Z", spans=[1]),
            "no_wall": run("d", "2026-10-01T10:00:00.000Z", spans=[{k: v for k, v in good.items() if k != "wallClockSeconds"}]),
            "no_tokens": run("e", "2026-10-01T10:00:00.000Z", spans=[{k: v for k, v in good.items() if k != "tokensByModel"}]),
            "tokens_not_object": run("f", "2026-10-01T10:00:00.000Z", spans=[{**good, "tokensByModel": {"m": 3}}]),
            "skill_not_str": run("g", "2026-10-01T10:00:00.000Z", spans=[{**good, "skill": 7}]),
            "date_not_str": run("h", "2026-10-01T10:00:00.000Z", date=20261001),
            "no_turns": run("i", "2026-10-01T10:00:00.000Z", spans=[{k: v for k, v in good.items() if k != "turns"}]),
            "tool_calls_not_number": run("j", "2026-10-01T10:00:00.000Z", spans=[{**good, "toolCalls": "3"}]),
            "figure_is_bool": run("k", "2026-10-01T10:00:00.000Z", spans=[{**good, "wallClockSeconds": True}]),
            "token_kind_missing": run("l", "2026-10-01T10:00:00.000Z", spans=[{**good, "tokensByModel": {"m": {"input": 1}}}]),
            "token_kind_not_number": run("m", "2026-10-01T10:00:00.000Z", spans=[
                {**good, "tokensByModel": {"m": {**good["tokensByModel"]["m"], "output": "0"}}}]),
        }
        for name, content in bad.items():
            write(folder, name + ".json", content)
        runs, skipped = saved_runs([folder])
        self.assertEqual(self.ids(runs), [("a", None)])
        self.assertEqual(skipped, len(bad))

    def test_runs_without_a_session_id_are_each_kept(self):
        folder = self.tmp / "d"
        write(folder, "a.json", {"start": "2026-10-01T10:00:00.000Z", "spans": [], "label": "a"})
        write(folder, "b.json", {"start": "2026-10-02T10:00:00.000Z", "spans": [], "label": "b"})
        write(folder, "c.json", {"start": "2026-10-02T10:00:00.000Z", "spans": [], "label": "c"})
        runs, _ = saved_runs([folder, folder])
        self.assertEqual([r["label"] for r in runs], ["a", "b", "c"])

    def test_runs_are_sorted_by_start(self):
        folder = self.tmp / "d"
        write(folder, "a.json", run("a", "2026-10-03T10:00:00.000Z"))
        write(folder, "b.json", run("b", "2026-10-01T10:00:00.000Z"))
        write(folder, "c.json", run("c", "2026-10-02T10:00:00.000Z"))
        runs, _ = saved_runs([folder])
        self.assertEqual([r["sessionId"] for r in runs], ["b", "c", "a"])


class ReadersAcceptBudgets(unittest.TestCase):
    """compare, analyse and report print the same for a saved run with a `budgets` field as without it."""
    HERE = Path(__file__).parent
    BUDGETS = [{"skill": "build-epic", "budget_usd": 25, "warn_at": 0.9, "enforced": True, "phase": "stopped",
                "spent_usd": 25.1, "estimated": False,
                "warnings": [{"at": "2026-12-23T01:00:00.000Z", "spent_usd": 22.6, "budget_usd": 25}],
                "stops": [{"at": "2026-12-23T02:00:00.000Z", "reason": "budget", "spent_usd": 25.1,
                           "budget_usd": 25}]}]

    def test_each_reader_prints_the_same_with_and_without_the_field(self):
        base = json.loads((self.HERE / "fixtures" / "run-steps.json").read_text(encoding="utf-8"))
        skill = next(s["skill"] for s in base["spans"] if s["skill"])
        base.setdefault("sessionId", "budgeted")
        outputs = {}
        for label, extra in (("without", {}), ("with", {"budgets": self.BUDGETS})):
            with tempfile.TemporaryDirectory() as folder:
                saved = Path(folder) / "run.json"
                saved.write_text(json.dumps({**base, **extra}), encoding="utf-8")
                commands = {"compare": ["compare.py", "--dir", folder], "analyse": ["analyse.py", skill, "--dir", folder],
                            "report": ["report.py", str(saved), "--today", "2026-12-24"]}
                for name, argv in commands.items():
                    proc = subprocess.run([sys.executable, str(self.HERE / argv[0]), *argv[1:]],
                                          capture_output=True, encoding="utf-8")
                    self.assertEqual(proc.returncode, 0, f"{name} {label}: {proc.stderr}")
                    outputs[(name, label)] = proc.stdout
        for name in ("compare", "analyse", "report"):
            self.assertEqual(outputs[(name, "with")], outputs[(name, "without")], name)


class RunDate(unittest.TestCase):
    def test_uses_the_runs_date_over_its_start(self):
        self.assertEqual(run_date(run("a", "2026-10-01T23:30:00.000Z", date="2026-10-02")), "2026-10-02")

    def test_a_version_2_run_without_date_is_dated_from_its_start(self):
        old = {"schemaVersion": 2, "sessionId": "a", "start": "2026-09-30T08:00:00.000Z", "spans": []}
        self.assertEqual(run_date(old), "2026-09-30")


class SkillMatches(unittest.TestCase):
    def test_a_plugin_skill_matches_its_short_name(self):
        self.assertTrue(skill_matches("plugin:renovate-prs", "renovate-prs"))

    def test_a_skill_matches_its_own_name(self):
        self.assertTrue(skill_matches("renovate-prs", "renovate-prs"))
        self.assertTrue(skill_matches("plugin:renovate-prs", "plugin:renovate-prs"))

    def test_a_different_skill_does_not_match(self):
        self.assertFalse(skill_matches("plugin:renovate-prs", "prs"))
        self.assertFalse(skill_matches("renovate-prs", "plugin:renovate-prs"))

    def test_no_skill_matches_only_activity_outside_any_skill(self):
        self.assertTrue(skill_matches(None, "no skill"))
        self.assertFalse(skill_matches(None, "renovate-prs"))
        self.assertFalse(skill_matches("renovate-prs", "no skill"))


if __name__ == "__main__":
    unittest.main()
