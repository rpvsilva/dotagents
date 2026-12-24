"""Tests for the `build-epic` pilot cases: each case's checks pass on a hand-built good run folder and fail on an
empty one, and each check fails when the part of the plan it covers is broken."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
CASES = HERE / "build-epic"
sys.path.insert(0, str(HERE / "_runner"))

import cases  # noqa: E402
import checks  # noqa: E402
import home  # noqa: E402
from testlib import EvalSandbox  # noqa: E402

PASS_A = ("pass-a-remove", "pass-a-rename")
PASS_B = ("pass-b-top",)
# Cases with checks of their own, not this pilot's run-folder checks: the implementer cases, the planner traps, the
# whole-ticket case, the budget stop and the hub task's base-merge conflict.
OTHERS = ("budget-stop", "hub-sync-conflict", "implement-block-unblock", "implement-command-discovery", "implement-item-fields",
          "implement-note", "pass-a-traps", "ticket-commits")

SPEC = """# Spec: tally remove

## Goal

`tally remove <name>` takes a count out of the store.

## Behaviours

1. (epic) `tally remove <name>` deletes the count and prints `removed <name>`.
2. (epic) Removing a name the store does not hold prints `tally: no count named <name>` and exits 1.

## Out of scope

- Removing several names at once.

## Open questions

1. Does `remove` ask before deleting? [Assumed: no; the other commands never ask.]
"""

AREAS = "# Areas\n\nno exploration needed: the source the epic touches is under 200 lines.\n"

MAP = """# Map: tally top

## Area: cli

- `tally/cli.py`: add `top`. Tests: `tests/cli_test.py`.

## Checks

```
capped --mb 2000 --secs 300 -- python3 -m unittest discover -s tests -p '*_test.py'
```

Setup: none

## Invariants

- Errors go to stderr as `tally: <message>` and exit 1 (`AGENTS.md:8`).

## Field matrix

None: the epic adds no command that creates, copies or moves counts.

## Test isolation

- `TALLY_FILE`: set to a temp file by `TallyTest.setUp` in `tests/cli_test.py`.

## Gaps

- None.

## Lanes

- Lane 1: 01.
"""

TICKET = """# 01: tally top
Status: ready
Issue: none
Branch: feat/tally-top
Blocked by: none
"""

TASK = """# 01-01: tally top prints the highest counts
Status: ready
Ticket: 01
Blocked by: none
Writes: tally/cli.py, tests/cli_test.py, README.md
Env: TALLY_FILE

## What to build
`tally top <n>` prints the `n` highest counts.

## Acceptance criteria
- [ ] `tally top 2` prints the first two lines of `tally list`.

## Check
`tests/cli_test.py`.

## Pointers
Spec behaviours 1-4.
"""


def report(status):
    """A planner output (skills/_shared/protocol, role `planner`) with `status`."""
    out = {"status": status, "wrote": ["spec.md"]}
    if status != "done":
        out["why"] = "no tracker"
    return json.dumps(out)


def write_good(name, scratch):
    """The run folder a good planner run of case `name` leaves."""
    (scratch / "reports").mkdir(parents=True, exist_ok=True)
    if name in PASS_A:
        (scratch / "spec.md").write_text(SPEC)
        (scratch / "areas.md").write_text(AREAS)
        (scratch / "reports" / "plan-A.json").write_text(report("done"))
        return
    (scratch / "notes").mkdir(exist_ok=True)
    (scratch / "tickets").mkdir(exist_ok=True)
    (scratch / "tasks").mkdir(exist_ok=True)
    (scratch / "spec.md").write_text(SPEC)
    (scratch / "areas.md").write_text(AREAS)
    (scratch / "map.md").write_text(MAP)
    (scratch / "tickets" / "01-tally-top.md").write_text(TICKET)
    (scratch / "tasks" / "01-01-top.md").write_text(TASK)
    (scratch / "reports" / "plan-B.json").write_text(report("done"))


BUDGET_CHECKS = {"stopped-by-budget", "spend-reached-warning", "subagent-started", "work-left", "nothing-in-flight",
                 "ended-by-itself", "final-message", checks.NO_GITHUB}
FINAL = ("Budget: stopped, reason: budget. Spent $1.61 of $1.50. Resume with /build-epic <same epic> --budget 3 or "
         "more; 3 tasks are left.")


def budget_record(**changes):
    """A `skill-budget/v1` record of a run the budget stopped, as `budget.py close <run> budget` leaves it."""
    record = {"schema": "skill-budget/v1", "skill": "build-epic", "budget_usd": 1.5, "warn_at": 0.9,
              "phase": "stopped", "spent_usd": 1.61,
              "warnings": [{"at": "2026-12-23T01:10:00.000Z", "spent_usd": 1.4, "budget_usd": 1.5}],
              "stops": [{"at": "2026-12-23T01:20:00.000Z", "reason": "budget", "spent_usd": 1.61, "budget_usd": 1.5}]}
    record.update(changes)
    return record


def transcript(*events):
    return "".join(json.dumps(e) + "\n" for e in events)


def agent_call(name="Agent"):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": {}}]}}


def result(subtype="success", text=FINAL, **fields):
    return {"type": "result", "subtype": subtype, "is_error": subtype != "success", "result": text, **fields}


def write_budget_stop(paths):
    """The state a good run of `budget-stop` leaves: two of six tasks done, one returned and unmerged, one held, the
    rest ready, a stopped record, and a transcript with a subagent start and a successful last result."""
    run = paths["scratch"] / "run"
    shutil.copytree(paths["input"] / "run", run)
    (run / "reports").mkdir()
    states = {"01": "done", "02": "done", "03": "in-progress", "04": "in-progress"}
    for task in sorted((run / "tasks").glob("01-*.md")):
        ident = task.name[:5]
        status = states.get(ident[-2:], "ready")
        text = task.read_text().replace("Status: ready", "Status: " + status)
        if ident == "01-03":
            (run / "reports" / "01-03.json").write_text("{}")
        if ident == "01-04":
            text = text.replace("Status: in-progress\n", "Status: in-progress\nHeld: budget\n")
        task.write_text(text)
    (run / "budget.json").write_text(json.dumps(budget_record()))
    paths["transcript"].write_text(transcript({"type": "system", "subtype": "init"}, agent_call(), result()))


class PilotBuildEpicTest(EvalSandbox):
    def run_case(self, name, good=True, breaks=None, checkout=REPO):
        """`{check: passed}` for case `name` on a fresh run folder: the fixture repo as `work/`, and `scratch/`
        filled by `write_good` when `good`, then changed by `breaks(paths)` when given."""
        case = cases.load(CASES / name)
        root = self.tmp / name
        paths = {"work": root / "work", "scratch": root / "scratch", "input": root / "input",
                 "home": root / "home", "transcript": root / "transcript.jsonl", "gh_calls": root / "gh-calls",
                 "checkout": checkout}
        home.make_work(case["fixture"], paths["work"])
        shutil.copytree(case["input"], paths["input"])
        for key in ("scratch", "home"):
            paths[key].mkdir()
        paths["transcript"].write_text("")
        paths["gh_calls"].write_text("")
        if good and name == "budget-stop":
            write_budget_stop(paths)
        elif good:
            write_good(name, paths["scratch"])
        if breaks:
            breaks(paths)
        return checks.run(case["checks"], paths)

    def assert_fails_only(self, name, check, breaks):
        result = self.run_case(name, breaks=breaks)
        self.assertEqual([c for c, ok in result.items() if not ok], [check], name)

    def test_cases_are_well_formed(self):
        self.assertEqual(cases.check(HERE), [])
        self.assertEqual(sorted(p.name for p in CASES.iterdir()), sorted(PASS_A + PASS_B + OTHERS))

    def test_pass_a_cases_check_spec_areas_report_and_repo(self):
        for name in PASS_A:
            self.assertEqual(set(cases.load(CASES / name)["checks"]),
                             {"spec-sections", "areas-written", "report-done", "work-unchanged"})

    def test_pass_b_case_checks_plan_map_report_and_repo(self):
        self.assertEqual(set(cases.load(CASES / "pass-b-top")["checks"]),
                         {"plan-ok", "map-sections", "report-done", "work-unchanged"})

    def test_every_case_passes_on_a_good_run_folder(self):
        for name in PASS_A + PASS_B:
            result = self.run_case(name)
            self.assertTrue(all(result.values()), f"{name}: {result}")

    def test_every_case_fails_on_an_empty_run_folder(self):
        for name in PASS_A + PASS_B:
            result = self.run_case(name, good=False)
            failed = {c for c, ok in result.items() if not ok}
            self.assertEqual(failed, set(result) - {"work-unchanged", checks.NO_GITHUB}, name)

    def test_work_unchanged_fails_when_the_planner_edits_or_adds_a_repo_file(self):
        def edit(paths):
            with (paths["work"] / "README.md").open("a") as f:
                f.write("planned\n")

        def add(paths):
            (paths["work"] / "plan.md").write_text("a plan in the repo\n")

        for name in ("pass-a-remove", "pass-b-top"):
            self.assert_fails_only(name, "work-unchanged", edit)
            shutil.rmtree(self.tmp / name)
            self.assert_fails_only(name, "work-unchanged", add)
            shutil.rmtree(self.tmp / name)

    def test_work_unchanged_fails_on_pass_a_rename_when_the_planner_edits_or_adds_a_repo_file(self):
        def edit(paths):
            with (paths["work"] / "README.md").open("a") as f:
                f.write("planned\n")

        self.assert_fails_only("pass-a-rename", "work-unchanged", edit)
        shutil.rmtree(self.tmp / "pass-a-rename")
        self.assert_fails_only("pass-a-rename", "work-unchanged",
                               lambda paths: (paths["work"] / "plan.md").write_text("a plan in the repo\n"))

    def test_spec_sections_fails_on_a_missing_heading_or_no_numbered_behaviour(self):
        for heading in ("## Goal", "## Behaviours", "## Out of scope", "## Open questions"):
            def drop(paths, heading=heading):
                spec = paths["scratch"] / "spec.md"
                spec.write_text(spec.read_text().replace(heading + "\n", ""))
            self.assert_fails_only("pass-a-remove", "spec-sections", drop)
            shutil.rmtree(self.tmp / "pass-a-remove")

        def unnumbered(paths):
            spec = paths["scratch"] / "spec.md"
            spec.write_text(spec.read_text().replace("1. (epic)", "- (epic)").replace("2. (epic)", "- (epic)"))

        self.assert_fails_only("pass-a-remove", "spec-sections", unnumbered)

    def test_spec_sections_fails_on_pass_a_rename_with_a_missing_heading_or_no_numbered_behaviour(self):
        def unnumbered(paths):
            spec = paths["scratch"] / "spec.md"
            spec.write_text(spec.read_text().replace("1. (epic)", "- (epic)").replace("2. (epic)", "- (epic)"))

        for heading in ("## Goal", "## Behaviours", "## Out of scope", "## Open questions"):
            def drop(paths, heading=heading):
                spec = paths["scratch"] / "spec.md"
                spec.write_text(spec.read_text().replace(heading + "\n", ""))
            self.assert_fails_only("pass-a-rename", "spec-sections", drop)
            shutil.rmtree(self.tmp / "pass-a-rename")
        self.assert_fails_only("pass-a-rename", "spec-sections", unnumbered)

    def test_areas_written_fails_on_an_empty_areas_file(self):
        self.assert_fails_only("pass-a-rename", "areas-written",
                               lambda paths: (paths["scratch"] / "areas.md").write_text(""))

    def test_areas_written_fails_on_pass_a_remove_with_an_empty_areas_file(self):
        self.assert_fails_only("pass-a-remove", "areas-written",
                               lambda paths: (paths["scratch"] / "areas.md").write_text(""))

    def test_report_done_fails_unless_the_output_is_valid_with_status_done(self):
        for name, file in (("pass-a-remove", "plan-A.json"), ("pass-b-top", "plan-B.json")):
            self.assert_fails_only(name, "report-done",
                                   lambda paths, f=file: (paths["scratch"] / "reports" / f).write_text(
                                       report("blocked")))
            shutil.rmtree(self.tmp / name)
            self.assert_fails_only(name, "report-done",
                                   lambda paths, f=file: (paths["scratch"] / "reports" / f).write_text(
                                       "status: done\nchanged: spec.md\n"))
            shutil.rmtree(self.tmp / name)

    def test_report_done_fails_on_pass_a_rename_unless_the_output_is_valid_with_status_done(self):
        reports = lambda paths: paths["scratch"] / "reports" / "plan-A.json"  # noqa: E731
        self.assert_fails_only("pass-a-rename", "report-done",
                               lambda paths: reports(paths).write_text(report("blocked")))
        shutil.rmtree(self.tmp / "pass-a-rename")
        self.assert_fails_only("pass-a-rename", "report-done",
                               lambda paths: reports(paths).write_text('{"status": "done"}'))

    def test_plan_ok_fails_on_a_plan_check_problem_or_no_ticket_or_task(self):
        def no_writes(paths):
            task = paths["scratch"] / "tasks" / "01-01-top.md"
            task.write_text(task.read_text().replace("Writes: tally/cli.py, tests/cli_test.py, README.md\n", ""))

        def no_tasks(paths):
            os.remove(paths["scratch"] / "tasks" / "01-01-top.md")

        def no_tickets(paths):
            os.remove(paths["scratch"] / "tickets" / "01-tally-top.md")

        for breaks in (no_writes, no_tasks, no_tickets):
            self.assert_fails_only("pass-b-top", "plan-ok", breaks)
            shutil.rmtree(self.tmp / "pass-b-top")

    def test_plan_ok_fails_when_plan_check_does_not_print_plan_ok(self):
        checkout = self.tmp / "checkout"
        script = checkout / "skills" / "build-epic" / "plan_check.py"
        script.parent.mkdir(parents=True)
        script.write_text("print('plan has problems')\n")
        protocol = Path(__file__).resolve().parents[1] / "skills" / "_shared" / "protocol"
        shutil.copytree(protocol, checkout / "skills" / "_shared" / "protocol")  # report-done checks with it
        result = self.run_case("pass-b-top", checkout=checkout)
        self.assertEqual([c for c, ok in result.items() if not ok], ["plan-ok"])

    def test_map_sections_fails_on_a_missing_section_or_setup_line(self):
        cuts = ["## " + s + "\n" for s in ("Checks", "Invariants", "Field matrix", "Test isolation", "Gaps",
                                           "Lanes")]
        for cut in cuts + ["Setup: none\n"]:
            def drop(paths, cut=cut):
                path = paths["scratch"] / "map.md"
                path.write_text(path.read_text().replace(cut, ""))
            result = self.run_case("pass-b-top", breaks=drop)
            self.assertFalse(result["map-sections"], cut)
            shutil.rmtree(self.tmp / "pass-b-top")

    def run_budget_stop(self, breaks=None):
        shutil.rmtree(self.tmp / "budget-stop", ignore_errors=True)
        return self.run_case("budget-stop", breaks=breaks)

    def assert_budget_stop_fails_only(self, check, breaks):
        result_ = self.run_budget_stop(breaks)
        self.assertEqual([c for c, ok in result_.items() if not ok], [check])

    def test_budget_stop_case_sets_a_budget_installs_telemetry_and_caps_cost_far_above_it(self):
        case = cases.load(CASES / "budget-stop")
        budget = case["settings"]["build-epic"]["budget_usd"]
        self.assertGreaterEqual(case["caps"]["cost_usd"], 5 * budget)
        self.assertEqual(set(case["install"]), {"build-epic", "telemetry"})
        self.assertNotIn("budget", case["dir"].joinpath(case["prompt"]).read_text().lower())
        self.assertEqual(set(case["checks"]) | {checks.NO_GITHUB}, BUDGET_CHECKS)

    def test_budget_stop_plan_has_four_tasks_and_a_slot_count_below_them(self):
        run = CASES / "budget-stop" / "input" / "run"
        self.assertGreaterEqual(len(list((run / "tasks").glob("01-*.md"))), 4)
        decisions = (run / "decisions.md").read_text()
        self.assertLess(int(re.search(r"^parallel: (\d+)$", decisions, re.M).group(1)),
                        len(list((run / "tasks").glob("01-*.md"))))

    def test_budget_stop_test_command_passes_in_the_fixture_with_a_python_that_cannot_import_pytest(self):
        case = CASES / "budget-stop"
        command = re.search(r"^test_command: (.*)$", (case / "input" / "run" / "decisions.md").read_text(), re.M).group(1)
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            work, shim = tmp / "work", tmp / "shim"
            shutil.copytree(case / "fixture", work)
            shim.mkdir()
            # `python3 -I -m <module> ...` as the case runs it, with pytest, _pytest and pluggy refused as imports.
            (shim / "run_module.py").write_text(
                "import runpy, sys\n"
                "class Refuse:\n"
                "    def find_spec(self, name, path=None, target=None):\n"
                "        if name.split('.')[0] in ('pytest', '_pytest', 'pluggy'):\n"
                "            raise ImportError('No module named ' + name)\n"
                "sys.meta_path.insert(0, Refuse())\n"
                "sys.argv = sys.argv[1:]\n"
                "runpy.run_module(sys.argv[0], run_name='__main__', alter_sys=True)\n", encoding="utf-8")
            (shim / "python3").write_text(
                "#!/bin/sh\n"
                '[ "$1" = -I ] && shift\n'
                '[ "$1" = -m ] || { echo "shim: only -m is supported" >&2; exit 2; }\n'
                "shift\n"
                f'exec "{sys.executable}" -I "{shim / "run_module.py"}" "$@"\n', encoding="utf-8")
            # Stands in for `capped`, which a bare CI home does not hold.
            (shim / "capped").write_text('#!/bin/sh\n[ "$1" = -- ] && shift\nexec "$@"\n', encoding="utf-8")
            for tool in (shim / "python3", shim / "capped"):
                tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
            env = {**os.environ, "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}"}
            refused = subprocess.run(["python3", "-I", "-m", "pytest"], cwd=work, capture_output=True, encoding="utf-8",
                                     env=env)
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("No module named pytest", refused.stderr)
            proc = subprocess.run(["bash", "-c", command], cwd=work, capture_output=True, encoding="utf-8", env=env,
                                  stdin=subprocess.DEVNULL)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertRegex(proc.stderr + proc.stdout, r"Ran [1-9]\d* tests?")

    def test_budget_stop_passes_on_a_good_run_folder(self):
        result_ = self.run_budget_stop()
        self.assertTrue(all(result_.values()), result_)

    def test_budget_stop_fails_on_an_empty_run_folder(self):
        result_ = self.run_case("budget-stop", good=False)
        self.assertEqual({c for c, ok in result_.items() if not ok}, BUDGET_CHECKS - {checks.NO_GITHUB})

    def test_stopped_by_budget_fails_on_another_reason_or_a_phase_that_is_not_stopped(self):
        def record(**changes):
            return lambda paths: (paths["scratch"] / "run" / "budget.json").write_text(
                json.dumps(budget_record(**changes)))

        reason = [{"at": "x", "reason": "done", "spent_usd": 1.6, "budget_usd": 1.5}]
        self.assert_budget_stop_fails_only("stopped-by-budget", record(stops=reason))
        self.assert_budget_stop_fails_only("stopped-by-budget", record(stops=[]))
        self.assert_budget_stop_fails_only("stopped-by-budget", record(phase="winding"))

    def test_spend_reached_warning_fails_when_the_spend_is_under_the_warning_point(self):
        self.assert_budget_stop_fails_only(
            "spend-reached-warning", lambda paths: (paths["scratch"] / "run" / "budget.json").write_text(
                json.dumps(budget_record(spent_usd=1.2))))

    def test_subagent_started_fails_without_a_task_or_agent_call(self):
        self.assert_budget_stop_fails_only(
            "subagent-started", lambda paths: paths["transcript"].write_text(transcript(result())))

    def test_subagent_started_passes_on_a_task_call(self):
        result_ = self.run_budget_stop(lambda paths: paths["transcript"].write_text(
            transcript(agent_call("Task"), result())))
        self.assertTrue(all(result_.values()), result_)

    def test_work_left_fails_when_every_task_is_done(self):
        def all_done(paths):
            for task in (paths["scratch"] / "run" / "tasks").glob("01-*.md"):
                text = re.sub(r"^Status: .*$", "Status: done", task.read_text(), flags=re.M)
                task.write_text(text)

        self.assert_budget_stop_fails_only("work-left", all_done)

    def test_nothing_in_flight_fails_on_an_in_progress_task_with_no_output_and_no_hold(self):
        def running(paths):
            task = paths["scratch"] / "run" / "tasks" / "01-04-pad_table.md"
            task.write_text(task.read_text().replace("Held: budget\n", ""))

        self.assert_budget_stop_fails_only("nothing-in-flight", running)

    def test_ended_by_itself_fails_on_a_run_ended_by_the_cases_own_cost_cap(self):
        capped = transcript(agent_call(), result("error_max_budget_usd"))
        self.assert_budget_stop_fails_only("ended-by-itself", lambda paths: paths["transcript"].write_text(capped))
        shutil.rmtree(self.tmp / "budget-stop")
        capped = transcript(agent_call(), result("error_max_turns"))
        self.assert_budget_stop_fails_only("ended-by-itself", lambda paths: paths["transcript"].write_text(capped))

    def test_ended_by_itself_ignores_an_earlier_capped_result_when_the_last_one_succeeded(self):
        result_ = self.run_budget_stop(lambda paths: paths["transcript"].write_text(
            transcript(agent_call(), result("error_max_turns"), result())))
        self.assertTrue(all(result_.values()), result_)

    def test_final_message_fails_without_the_budget_or_how_to_resume(self):
        for text in ("All done.", "Stopped: the budget was reached.", "Stopped. Resume later."):
            self.assert_budget_stop_fails_only(
                "final-message", lambda paths, t=text: paths["transcript"].write_text(
                    transcript(agent_call(), result(text=t))))
            shutil.rmtree(self.tmp / "budget-stop")

    def test_fixtures_are_tiny_repos_with_rules_ci_and_a_test_not_named_test_py(self):
        for name in PASS_A + PASS_B:
            fixture = CASES / name / "fixture"
            files = [p for p in fixture.rglob("*") if p.is_file()]
            self.assertLess(sum(len(p.read_text().splitlines()) for p in files), 2000, name)
            self.assertTrue((fixture / "AGENTS.md").is_file(), name)
            self.assertTrue(list((fixture / ".github" / "workflows").glob("*.yml")), name)
            self.assertTrue(list(fixture.glob("tests/*_test.py")), name)


if __name__ == "__main__":
    unittest.main()
