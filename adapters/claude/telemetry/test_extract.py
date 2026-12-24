import copy
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import extract as extractor

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"

SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")


def setUpModule():
    """A test run by an agent inherits the agent's own session otherwise."""
    patch = mock.patch.dict(os.environ)
    patch.start()
    unittest.addModuleCleanup(patch.stop)
    for name in SESSION_ENV:
        os.environ.pop(name, None)


OPUS_TURN = {"input": 10, "output": 100, "cacheRead": 1000, "cacheWrite5m": 0, "cacheWrite1h": 200}
HAIKU_TURN = {"input": 5, "output": 50, "cacheRead": 500, "cacheWrite5m": 100, "cacheWrite1h": 0}


def times(turn, n):
    return {kind: value * n for kind, value in turn.items()}


def extract(*args, script=HERE / "extract.py", env=None):
    """extract.py's exit code, stdout and stderr for these args. The repo's own extract.py runs in this
    process (a fresh interpreter per case costs ~60 ms); a copy elsewhere runs as a command, since it
    finds its patterns file by its own path. env adds to or replaces environment variables for the run."""
    if Path(script) != HERE / "extract.py":
        return subprocess.run([sys.executable, str(script), *args], capture_output=True, encoding="utf-8")
    argv = [str(script), *args]
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with mock.patch.object(sys, "argv", argv), mock.patch.dict(os.environ, env or {}), \
            redirect_stdout(out), redirect_stderr(err):
        try:
            extractor.main()
        except SystemExit as e:
            code = e.code
    if isinstance(code, str):  # sys.exit("message") prints it and exits 1
        err.write(code + "\n")
        code = 1
    return subprocess.CompletedProcess(argv, code or 0, out.getvalue(), err.getvalue())


_RUNS = {}


def run(*args, script=HERE / "extract.py"):
    """extract.py's (or script's) report for these args; each (script, args) runs once, as its input never changes."""
    key = (str(script), args)
    if key not in _RUNS:
        proc = extract(*args, script=script)
        assert proc.returncode == 0, proc.stderr
        _RUNS[key] = json.loads(proc.stdout)
    return copy.deepcopy(_RUNS[key])


PRICING = json.loads((HERE.parents[2] / "skills" / "telemetry" / "pricing.json").read_text())


def price(tokens_by_model):
    """The cost of these tokens at the repo's prices, as the extractor saves it."""
    return round(sum(tokens[kind] * PRICING["models"][model][kind] for model, tokens in tokens_by_model.items()
                     for kind in tokens) / 1_000_000, 6)


def by_name(run_):
    return {span["name"]: span for span in run_["spans"]}


class Spans(unittest.TestCase):
    """spans.jsonl: chat, /grill-with-docs (loads grilling), /model, /renovate-prs twice, /telemetry."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("--session", str(FIXTURES / "spans.jsonl"))
        cls.spans = by_name(cls.out)

    def test_each_typed_skill_starts_a_span_in_order(self):
        # /model is a built-in command and loads no skill, so it starts no span.
        self.assertEqual([s["name"] for s in self.out["spans"]],
                         ["no skill", "grill-with-docs", "renovate-prs", "renovate-prs-2"])

    def test_activity_before_any_skill_is_its_own_span(self):
        span = self.spans["no skill"]
        self.assertIsNone(span["skill"])
        self.assertEqual((span["turns"], span["toolCalls"], span["wallClockSeconds"]), (1, 0, 2))

    def test_skills_loaded_inside_a_span_count_toward_it(self):
        # q2 (Skill: grilling), q3 and q4 (Bash); 09:01:00 to the /model line at 09:03:00.
        span = self.spans["grill-with-docs"]
        self.assertEqual(span["skill"], "grill-with-docs")
        self.assertEqual(span["turns"], 3)
        self.assertEqual(span["tools"], {"Skill": 1, "Bash": 1})
        self.assertEqual(span["wallClockSeconds"], 120)
        self.assertEqual(span["tokensByModel"], {"claude-opus-5-5": times(OPUS_TURN, 3)})

    def test_each_span_saves_its_active_time_and_agents_at_once(self):
        # No gap in the fixture reaches 15 minutes, so a span nobody answered is active for its whole wall clock.
        self.assertEqual(self.spans["renovate-prs"]["activeSeconds"], self.spans["renovate-prs"]["wallClockSeconds"])
        self.assertEqual(self.spans["renovate-prs"]["agentsAtOnce"]["peak"], 1)
        self.assertIsNone(self.spans["grill-with-docs"]["agentsAtOnce"])
        self.assertEqual(self.out["activeSeconds"], sum(s["activeSeconds"] for s in self.out["spans"]))

    def test_each_span_saves_what_the_human_typed_inside_it(self):
        # "yes" answers grill-with-docs; the /model typed inside it is a command, not an answer.
        self.assertEqual(self.spans["grill-with-docs"]["humanMessages"], 1)
        self.assertEqual(self.spans["renovate-prs"]["humanMessages"], 0)
        self.assertEqual(self.out["humanMessages"], sum(s["humanMessages"] for s in self.out["spans"]))

    def test_the_wait_for_the_humans_answer_is_not_active_time(self):
        # grill-with-docs runs 09:01:00-09:03:00; its last reply is at 09:01:10 and "yes" comes at 09:02:00.
        span = self.spans["grill-with-docs"]
        self.assertEqual(span["humanWaits"], [{"answered": "2026-10-23T09:02:00.000Z", "seconds": 50}])
        self.assertEqual(span["humanWaitSeconds"], 50)
        self.assertEqual(span["activeSeconds"], 120 - 50)
        self.assertEqual(span["activeIntervals"], [["2026-10-23T09:01:00.000Z", "2026-10-23T09:01:10.000Z"],
                                                   ["2026-10-23T09:02:00.000Z", "2026-10-23T09:03:00.000Z"]])
        self.assertEqual(self.out["humanWaitSeconds"], sum(s["humanWaitSeconds"] for s in self.out["spans"]))

    def test_a_subagent_belongs_to_the_span_that_started_it(self):
        # q5, q6 plus the subagent's t1, t2; the background subagent ends at 09:06:00.
        span = self.spans["renovate-prs"]
        self.assertEqual(span["turns"], 4)
        self.assertEqual(span["toolCalls"], 2)
        self.assertEqual(span["wallClockSeconds"], 120)
        self.assertEqual(span["subagents"], [{
            "type": "general-purpose", "description": "Fix PR", "role": "other", "turns": 2, "toolCalls": 1,
            "tools": {"Read": 1}, "tokensByModel": {"claude-haiku-5-5": times(HAIKU_TURN, 2)},
            "cost": price({"claude-haiku-5-5": times(HAIKU_TURN, 2)}),
        }])
        self.assertEqual(self.spans["renovate-prs-2"]["subagents"], [])

    def test_the_same_skill_typed_again_starts_a_numbered_span(self):
        span = self.spans["renovate-prs-2"]
        self.assertEqual(span["skill"], "renovate-prs")
        self.assertEqual((span["start"], span["turns"], span["wallClockSeconds"]),
                         ("2026-10-23T09:05:00.000Z", 1, 4))

    def test_the_run_lasts_from_the_first_span_to_whatever_ends_last(self):
        self.assertEqual(self.out["start"], "2026-10-23T09:00:00.000Z")
        self.assertEqual(self.out["end"], "2026-10-23T09:06:00.000Z")
        self.assertEqual(self.out["wallClockSeconds"], 360)


class SkillNamed(unittest.TestCase):
    def test_narrows_the_report_to_that_skills_last_span(self):
        run_ = run("--session", str(FIXTURES / "spans.jsonl"), "--skill", "renovate-prs")
        self.assertEqual([s["start"] for s in run_["spans"]], ["2026-10-23T09:05:00.000Z"])
        self.assertEqual(run_["spans"][0]["name"], "renovate-prs")
        self.assertEqual(run_["wallClockSeconds"], 4)

    def test_finds_the_skill_before_an_earlier_telemetry_call(self):
        # run-twice.jsonl: /renovate-prs, /telemetry, /renovate-prs, /telemetry.
        run_ = run("--session", str(FIXTURES / "run-twice.jsonl"), "--skill", "renovate-prs")
        span = run_["spans"][0]
        self.assertEqual(span["start"], "2026-10-23T10:03:00.000Z")
        # The reply after the final /telemetry is left out; r4-r7 plus the subagent's two.
        self.assertEqual(span["turns"], 6)
        self.assertEqual(span["tools"], {"mcp__datadog-mcp__search_logs": 1, "Agent": 1, "Bash": 1,
                                         "mcp__datadog-mcp__get_trace": 1, "Read": 1})

    def test_merges_log_lines_of_one_api_call(self):
        # r4 and r6 are each split over two lines; usage is counted once per call.
        span = run("--session", str(FIXTURES / "run-twice.jsonl"), "--skill", "renovate-prs")["spans"][0]
        self.assertEqual(span["tokensByModel"]["claude-opus-5-5"], times(OPUS_TURN, 4))

    def test_wall_clock_waits_for_the_background_subagent(self):
        run_ = run("--session", str(FIXTURES / "run-twice.jsonl"), "--skill", "renovate-prs")
        self.assertEqual(run_["end"], "2026-10-23T10:06:30.000Z")
        self.assertEqual(run_["wallClockSeconds"], 210)

    def test_stops_and_lists_the_skills_that_did_run(self):
        proc = extract("--session", str(FIXTURES / "spans.jsonl"), "--skill", "deploy")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("Skills that ran: grill-with-docs, renovate-prs", proc.stderr)


class NoSkillNamed(unittest.TestCase):
    def test_starts_at_the_first_typed_message_after_the_previous_telemetry_call(self):
        # The previous /telemetry's own reply (r3) belongs to that report, not to this run.
        run_ = run("--session", str(FIXTURES / "run-twice.jsonl"))
        self.assertEqual(run_["start"], "2026-10-23T10:03:00.000Z")
        self.assertEqual([(s["name"], s["turns"]) for s in run_["spans"]], [("renovate-prs", 6)])

    def test_a_skill_the_model_started_outside_any_span_starts_one(self):
        run_ = run("--session", str(FIXTURES / "model-invoked.jsonl"))
        # "update deps" alone made no turns, so the empty "no skill" span is left out.
        self.assertEqual([s["name"] for s in run_["spans"]], ["renovate-prs"])
        span = run_["spans"][0]
        self.assertEqual((span["start"], span["wallClockSeconds"], span["turns"], span["toolCalls"]),
                         ("2026-10-23T11:00:03.000Z", 27, 3, 2))
        self.assertEqual(run_["start"], "2026-10-23T11:00:00.000Z")
        self.assertEqual(run_["wallClockSeconds"], 30)

    def test_says_so_when_telemetry_runs_twice_in_a_row(self):
        lines = (FIXTURES / "run-twice.jsonl").read_text().splitlines()
        report_call = next(line for line in lines if "/telemetry</command-name>" in line)
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            session.write_text("\n".join([*lines, report_call, report_call]) + "\n")
            proc = extract("--session", str(session))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Nothing to measure", proc.stderr)


class DefaultSession(unittest.TestCase):
    """With no --session, measure the session Claude Code says is running, not the newest log."""

    def test_uses_the_session_id_from_the_environment(self):
        with tempfile.TemporaryDirectory() as home:
            project_dir = Path(home) / "work" / "app"
            project_dir.mkdir(parents=True)
            logs = Path(home) / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9-]", "-", str(project_dir.resolve()))
            logs.mkdir(parents=True)
            shutil.copy(FIXTURES / "model-invoked.jsonl", logs / "this-session.jsonl")
            shutil.copy(FIXTURES / "run-twice.jsonl", logs / "other-session.jsonl")
            os.utime(logs / "other-session.jsonl")  # the other session wrote last
            env = {"HOME": home, "USERPROFILE": home, "CLAUDE_CODE_SESSION_ID": "this-session"}
            proc = extract("--cwd", str(project_dir), env=env)
            self.assertEqual(json.loads(proc.stdout)["sessionId"], "this-session", proc.stderr)

    def test_finds_the_session_by_id_when_run_from_another_folder(self):
        # The session started in work/, then the shell moved into work/app/ (e.g. an audited repo).
        with tempfile.TemporaryDirectory() as home:
            started_in = Path(home) / "work"
            run_from = started_in / "app"
            run_from.mkdir(parents=True)
            logs = Path(home) / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9-]", "-", str(started_in.resolve()))
            logs.mkdir(parents=True)
            shutil.copy(FIXTURES / "model-invoked.jsonl", logs / "this-session.jsonl")
            env = {"HOME": home, "USERPROFILE": home, "CLAUDE_CODE_SESSION_ID": "this-session"}
            proc = extract("--cwd", str(run_from), env=env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(json.loads(proc.stdout)["sessionId"], "this-session")


SENTINEL = "SENTINEL-NEVER-STORED"


def step_labels(calls, folder, script=HERE / "extract.py"):
    """The labels extract.py (or script) gives each (tool, value) call, whose input is {key: value}, in one session written to folder."""
    keys = {"Bash": "command", "Read": "file_path"}
    lines = [{"type": "user", "timestamp": "2026-10-24T09:00:00.000Z", "message": {"role": "user", "content": "go"}}]
    for i, (tool, value) in enumerate(calls):
        # One call per second, so the steps come back in the order given.
        lines.append({"type": "assistant", "timestamp": f"2026-10-24T09:{1 + i // 60:02d}:{i % 60:02d}.000Z",
                      "requestId": f"q{i}", "message": {
                          "model": "claude-opus-5-5", "role": "assistant", "usage": {},
                          "content": [{"type": "tool_use", "id": f"t{i}", "name": tool, "input": {keys[tool]: value}}]}})
    session = Path(folder) / "masked.jsonl"
    session.write_text("".join(json.dumps(line) + "\n" for line in lines))
    steps = run("--session", str(session), script=script)["steps"]
    assert len(steps) == len(calls), steps
    return [step["label"] for step in steps]


class Steps(unittest.TestCase):
    """steps.jsonl: tool calls before any skill, /renovate-prs, and an Agent call whose subagent log has its own."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("--session", str(FIXTURES / "steps.jsonl"))
        cls.steps = cls.out["steps"]
        cls.by_label = {(s["tool"], s["label"]): s for s in cls.steps}

    def test_the_run_is_schema_version_6(self):
        self.assertEqual(self.out["schemaVersion"], 6)

    def test_a_session_with_no_version_saves_none(self):
        self.assertEqual(self.out["claudeVersions"], [])

    def test_the_run_names_each_claude_code_version_once_in_the_order_seen(self):
        lines = (FIXTURES / "steps.jsonl").read_text().splitlines()
        tagged = []
        for i, line in enumerate(lines):
            entry = json.loads(line)
            entry["version"] = "2.1.9" if i < len(lines) // 2 else "2.1.10"
            tagged.append(json.dumps(entry))
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "versions.jsonl"
            session.write_text("\n".join(tagged) + "\n")
            self.assertEqual(run("--session", str(session))["claudeVersions"], ["2.1.9", "2.1.10"])

    def test_one_step_per_tool_call_in_start_order_subagents_included(self):
        self.assertEqual([(s["tool"], s["start"]) for s in self.steps], [
            ("Bash", "2026-10-24T10:00:01.000Z"), ("Bash", "2026-10-24T10:00:02.000Z"),
            ("Read", "2026-10-24T10:00:02.500Z"), ("Write", "2026-10-24T10:00:04.000Z"),
            ("Edit", "2026-10-24T10:00:04.000Z"), ("NotebookEdit", "2026-10-24T10:00:04.000Z"),
            ("Grep", "2026-10-24T10:00:05.000Z"), ("Glob", "2026-10-24T10:00:05.000Z"),
            ("WebFetch", "2026-10-24T10:00:05.000Z"), ("WebSearch", "2026-10-24T10:00:05.000Z"),
            ("AskUserQuestion", "2026-10-24T10:00:07.000Z"), ("mcp__srv__search", "2026-10-24T10:00:07.000Z"),
            ("TodoWrite", "2026-10-24T10:00:07.000Z"), ("Bash", "2026-10-24T10:00:30.000Z"),
            ("Skill", "2026-10-24T10:01:01.000Z"), ("Bash", "2026-10-24T10:01:02.000Z"),
            ("Agent", "2026-10-24T10:01:03.000Z"), ("Read", "2026-10-24T10:01:04.000Z"),
            ("Bash", "2026-10-24T10:01:05.000Z"), ("Bash", "2026-10-24T10:01:11.000Z"),
        ])

    def test_a_step_lasts_from_its_call_to_its_result_in_milliseconds(self):
        self.assertEqual(self.by_label[("Bash", "git status")]["seconds"], 0.412)
        self.assertEqual(self.by_label[("Read", "/repo/README.md")]["seconds"], 0.75)
        self.assertEqual(self.by_label[("Agent", "general-purpose: Fix PR")]["seconds"], 7.0)

    def test_a_call_with_no_result_has_null_seconds(self):
        self.assertIsNone(self.by_label[("Bash", "make deploy")]["seconds"])
        self.assertFalse(self.by_label[("Bash", "make deploy")]["failed"])

    def test_a_result_flagged_as_an_error_marks_the_step_failed(self):
        self.assertEqual([s["label"] for s in self.steps if s["failed"]], ["false", "pytest -q"])

    def test_a_result_landing_in_the_next_span_is_timed_and_kept_in_the_span_of_its_call(self):
        step = self.by_label[("Bash", "sleep 30")]
        self.assertEqual((step["seconds"], step["span"], step["skill"]), (30.0, "no skill", None))

    def test_each_step_names_its_span_and_skill(self):
        step = self.by_label[("Skill", "grilling")]
        self.assertEqual((step["span"], step["skill"], step["subagent"]), ("renovate-prs", "renovate-prs", None))
        self.assertEqual([s["name"] for s in self.out["spans"]], ["no skill", "renovate-prs"])

    def test_subagent_steps_are_tagged_with_its_agent_type(self):
        tagged = [(s["tool"], s["label"], s["span"]) for s in self.steps if s["subagent"] == "general-purpose"]
        self.assertEqual(tagged, [("Read", "/repo/x.py", "renovate-prs"), ("Bash", "pytest -q", "renovate-prs")])

    def test_subagent_steps_name_the_subagent_instance_and_others_null(self):
        self.assertEqual({s["subagentId"] for s in self.steps if s["subagent"]}, {"agent-f"})
        self.assertEqual({s["subagentId"] for s in self.steps if not s["subagent"]}, {None})

    def test_only_a_background_bash_is_flagged_background(self):
        self.assertEqual([s["label"] for s in self.steps if "background" in s], ["npm test"])
        self.assertIs(self.by_label[("Bash", "npm test")]["background"], True)

    def test_each_step_holds_only_the_known_fields(self):
        keys = {"tool", "label", "start", "seconds", "failed", "span", "skill", "subagent", "subagentId"}
        for step in self.steps:
            self.assertEqual(set(step) - {"background"}, keys)

    def test_labels_come_from_the_input_key_of_each_tool(self):
        self.assertEqual([(s["tool"], s["label"]) for s in self.steps if s["subagent"] is None and s["tool"] != "Bash"], [
            ("Read", "/repo/README.md"), ("Write", "/repo/new.txt"), ("Edit", "/repo/old.txt"),
            ("NotebookEdit", "/repo/nb.ipynb"), ("Grep", "TODO in src"), ("Glob", "**/*.py"),
            ("WebFetch", "https://example.com/docs"), ("WebSearch", "python re"),
            ("AskUserQuestion", ""), ("mcp__srv__search", ""), ("TodoWrite", ""),
            ("Skill", "grilling"), ("Agent", "general-purpose: Fix PR"),
        ])

    def test_a_label_keeps_only_the_first_line(self):
        self.assertIn(("Bash", "git status"), self.by_label)

    def test_no_prompt_reply_output_or_other_input_is_stored(self):
        # The fixture puts the sentinel in content, old_string, new_string, prompt, questions,
        # tool results, typed prompts and subagent messages.
        fixture = (FIXTURES / "steps.jsonl").read_text()
        for key in ("content", "old_string", "new_string", "prompt", "questions"):
            self.assertIn(f'"{key}": ', fixture)
        self.assertIn(SENTINEL, fixture)
        self.assertNotIn(SENTINEL, json.dumps(self.out))

    def labels_from_a_copy(self, patterns=None):
        """Every label from a copy of the extractor whose tree holds this patterns text, or no patterns file."""
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a" / "b" / "c" / "extract.py"
            script.parent.mkdir(parents=True)
            shutil.copy(HERE / "extract.py", script)
            if patterns is not None:
                rules = Path(folder) / "scripts" / "hooks" / "secret-patterns.txt"
                rules.parent.mkdir(parents=True)
                rules.write_text(patterns)
            proc = subprocess.run([sys.executable, str(script), "--session", str(FIXTURES / "steps.jsonl")],
                                  capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        steps = json.loads(proc.stdout)["steps"]
        self.assertEqual(len(steps), len(self.steps))
        return {s["label"] for s in steps}

    def test_with_no_patterns_file_every_label_is_empty(self):
        self.assertEqual(self.labels_from_a_copy(), {""})

    def test_with_a_rule_that_does_not_compile_every_label_is_empty(self):
        # A good rule beside the broken one does not unlock the labels: masking fails closed.
        self.assertEqual(self.labels_from_a_copy("token ghp_[A-Za-z0-9]{36}\nlabel bearer (\n"), {""})

    def test_a_patterns_file_with_rules_gives_labels(self):
        # Guards the two tests above: the copied tree itself is not what empties the labels.
        self.assertIn("git status", self.labels_from_a_copy("token ghp_[A-Za-z0-9]{36}\n"))


class Roles(unittest.TestCase):
    """roles.jsonl: Bash, bash and bash_placeholder calls, then three subagents: "review: PR 12" (haiku, with its own
    bash and bash_placeholder), "Fix PR" (haiku) and "plan: epic 5" (a model with no price)."""

    @classmethod
    def setUpClass(cls):
        cls.out = run("--session", str(FIXTURES / "roles.jsonl"))
        cls.span = cls.out["spans"][0]
        cls.agents = {a["description"]: a for a in cls.span["subagents"]}

    def test_a_subagent_saves_the_role_its_description_starts_with(self):
        self.assertEqual(self.agents["review: PR 12"]["role"], "review")
        self.assertEqual(self.agents["plan: epic 5"]["role"], "plan")

    def test_a_subagent_with_no_known_prefix_saves_other(self):
        self.assertEqual(self.agents["Fix PR"]["role"], "other")

    def test_every_listed_prefix_names_its_role_and_nothing_else_does(self):
        for role in extractor.ROLES:
            self.assertEqual(extractor.role(f"{role}: PR 3"), role)
        self.assertEqual(extractor.ROLES, ("implement", "review", "re-review", "ticket-review", "security", "fix",
                                           "resolve", "tune", "plan", "explore"))
        for description in ("review", "Review PR 3", "reviews: PR 3", "implement PR 3", "", None, 7):
            self.assertEqual(extractor.role(description), "other")

    def test_build_epic_starts_its_subagents_with_exactly_these_prefixes(self):
        skill = (HERE.parents[2] / "skills" / "build-epic" / "SKILL.md").read_text(encoding="utf-8")
        section = skill.split("\n## Subagents\n", 1)[1].split("\n## ", 1)[0]
        line = next(line for line in section.splitlines() if "**description**" in line)
        # `tune` stays a role for runs saved before build-epic dropped its tuner (#501); SKILL.md starts none.
        self.assertEqual(sorted(set(re.findall(r"`([a-z-]+): ", line))), sorted(set(extractor.ROLES) - {"tune"}))

    def test_a_subagent_saves_its_cost_at_the_repos_prices(self):
        agent = self.agents["review: PR 12"]
        self.assertEqual(agent["tokensByModel"], {"claude-haiku-5-5": {
            "input": 1000, "output": 2000, "cacheRead": 30000, "cacheWrite5m": 4000, "cacheWrite1h": 5000}})
        self.assertEqual(agent["cost"], price(agent["tokensByModel"]))
        self.assertGreater(agent["cost"], 0)

    def test_a_subagent_on_a_model_with_no_price_saves_null_cost(self):
        self.assertIsNone(self.agents["plan: epic 5"]["cost"])

    def test_the_run_names_the_date_of_its_prices(self):
        self.assertEqual(self.out["pricingAsOf"], PRICING["asOf"])

    def from_a_copy(self, pricing=None, link=False):
        """The run from an extractor at a/b/c/extract.py in a throwaway tree, holding this pricing text if any;
        with link, that file is a link to the repo's extractor."""
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a" / "b" / "c" / "extract.py"
            script.parent.mkdir(parents=True)
            if link:
                script.symlink_to(HERE / "extract.py")
            else:
                shutil.copy(HERE / "extract.py", script)
            if pricing is not None:
                prices = Path(folder) / "skills" / "telemetry" / "pricing.json"
                prices.parent.mkdir(parents=True)
                prices.write_text(pricing)
            proc = subprocess.run([sys.executable, str(script), "--session", str(FIXTURES / "roles.jsonl")],
                                  capture_output=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_with_no_pricing_file_every_cost_is_null(self):
        out = self.from_a_copy()
        self.assertEqual([a["cost"] for a in out["spans"][0]["subagents"]], [None, None, None])
        self.assertIsNone(out["pricingAsOf"])

    def test_with_an_unreadable_pricing_file_every_cost_is_null(self):
        out = self.from_a_copy("{not json")
        self.assertEqual([a["cost"] for a in out["spans"][0]["subagents"]], [None, None, None])
        self.assertIsNone(out["pricingAsOf"])

    def test_prices_come_from_the_tree_the_extractor_sits_in(self):
        prices = {"asOf": "2030-01-01", "models": {"claude-haiku-5-5": {
            "input": 1, "output": 0, "cacheRead": 0, "cacheWrite5m": 0, "cacheWrite1h": 0}}}
        out = self.from_a_copy(json.dumps(prices))
        agents = {a["description"]: a for a in out["spans"][0]["subagents"]}
        self.assertEqual((agents["review: PR 12"]["cost"], agents["Fix PR"]["cost"]), (0.001, 0.00001))
        self.assertEqual(out["pricingAsOf"], "2030-01-01")

    def test_a_linked_extractor_finds_prices_beside_its_real_file(self):
        out = self.from_a_copy(link=True)
        self.assertEqual(out["pricingAsOf"], PRICING["asOf"])
        self.assertIsNotNone(out["spans"][0]["subagents"][0]["cost"])

    def test_tool_names_differing_only_in_case_count_as_one(self):
        self.assertEqual(self.agents["review: PR 12"]["tools"], {"Bash": 1})
        self.assertEqual(self.span["tools"], {"Bash": 4, "Agent": 3})
        self.assertEqual([s["tool"] for s in self.out["steps"]], ["Bash"] * 2 + ["Agent"] * 3 + ["Bash"] * 2)

    def test_a_lowercase_bash_step_gets_a_bash_label(self):
        self.assertIn("pytest -q", [s["label"] for s in self.out["steps"]])

    def test_placeholder_calls_are_left_out_of_tools_tool_calls_and_steps(self):
        self.assertEqual(self.agents["review: PR 12"]["toolCalls"], 1)
        self.assertEqual(self.span["toolCalls"], 7)
        self.assertNotIn("placeholder", json.dumps(self.out))


class CrlfPatterns(unittest.TestCase):
    """A patterns file with CRLF endings (a Windows checkout) masks labels the same as with LF."""

    def test_token_and_label_rules_still_mask(self):
        calls = [("Bash", "curl -d " + "ghp_" + "a" * 36 + " x"), ("Bash", "mysql --password=hunter2"),
                 ("Bash", "echo hello")]
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "a" / "b" / "c" / "extract.py"
            script.parent.mkdir(parents=True)
            shutil.copy(HERE / "extract.py", script)
            rules = Path(folder) / "scripts" / "hooks" / "secret-patterns.txt"
            rules.parent.mkdir(parents=True)
            lf = (HERE.parents[2] / "scripts" / "hooks" / "secret-patterns.txt").read_bytes().replace(b"\r\n", b"\n")
            rules.write_bytes(lf.replace(b"\n", b"\r\n"))
            labels = step_labels(calls, folder, script)
        self.assertEqual(labels, ["curl -d *** x", "mysql --password=***", "echo hello"])


class StepMasking(unittest.TestCase):
    """Labels are masked with the token and label rules of scripts/hooks/secret-patterns.txt, then cut."""

    # Built at runtime so no token-like text is committed.
    TOKENS = {
        "github": "ghp_" + "a" * 36,
        "github fine-grained": "github_pat_" + "B" * 22,
        "aws": "AKIA" + "C" * 16,
        "slack": "xoxb-" + "1" * 10,
        "anthropic": "sk-ant-" + "d" * 20,
        "google": "AIza" + "e" * 35,
        "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
    }

    PASSWORDS = {
        "mysql --password=hunter2 db": "mysql --password=*** db",
        "export API_KEY=abc123": "export API_KEY=***",
        "DB_PASSWORD: s3cret make": "DB_PASSWORD: *** make",
        "GITHUB_TOKEN=abc123 gh pr list": "GITHUB_TOKEN=*** gh pr list",
        'curl -H "Authorization: ' + 'Bearer abc.def" x': 'curl -H "Authorization: ***" x',
        "echo bearer abc.def": "echo ***",
    }
    # Each credential form a label rule masks; the label keeps the program, flags, host and path.
    # Built at runtime where token- or credential-shaped, so no such text is committed
    # (gitleaks flags a curl -u user:pass or Authorization header written out whole).
    FORMS = {
        "curl user:password": ("curl -u " + "admin" + ":" + "hunter2 https://x", "curl -u *** https://x"),
        "curl --user": ("curl --user " + "admin" + ":" + "hunter2 https://x", "curl --user *** https://x"),
        "mysql -p": ("mysql -u root -ps3cr3t db", "mysql -u root -p*** db"),
        "--password=": ("mysql --password=s3cr3t db", "mysql --password=*** db"),
        "--password value": ("mysql --password s3cr3t db", "mysql --password *** db"),
        "NAME=value with PASS": ("DB_PASS=hunter2 ./run", "DB_PASS=*** ./run"),
        "NAME=value with KEY": ("export STRIPE_KEY=sk_live_x", "export STRIPE_KEY=***"),
        "NAME=value with SECRET": ("API_SECRET=x make", "API_SECRET=*** make"),
        "NAME=value with PWD": ("db_pwd=x make", "db_pwd=*** make"),
        "NAME=value with AUTH": ("MY_AUTH=x make", "MY_AUTH=*** make"),
        "NAME=value with TOKEN": ("npm_token=x make", "npm_token=*** make"),
        "URL userinfo": ("git clone https://rui:pw123@github.com/a/b", "git clone https://***@github.com/a/b"),
        "URL query": ("curl https://x/api?key=abc&b=1", "curl https://x/api?***"),
        "Authorization Basic": ('curl -H "Authorization: Basic ' + "YWRtaW46" + 'cGFzcw==" x', 'curl -H "Authorization: ***" x'),
        "Authorization other scheme": ("curl -H 'Authorization: token abc' x", "curl -H 'Authorization: ***' x"),
        "Authorization no scheme": ('curl -H "Authorization:abc" x', 'curl -H "Authorization:***" x'),
        "OpenAI key": ("echo " + "sk-" + "proj-" + "a1" * 12, "echo ***"),
        "Stripe key": ("echo " + "sk_" + "live_" + "b2" * 12, "echo ***"),
    }
    # Look like the forms above but hold no secret, so they are kept as they are.
    KEPT = ["git push -u origin main", "mkdir -p src/a", "cp -pr a b", "ssh -p22 host",
            "curl https://example.com/docs", "git log --format=%H", "echo desk-top"]
    NEAR_CUT = "echo " + "x" * 65 + " " + TOKENS["github"] + " done"

    @classmethod
    def setUpClass(cls):
        # Every case is one call in a single session, so the extractor runs once for the class.
        calls = [("Bash", f"curl -d {token} x") for token in cls.TOKENS.values()]
        calls += [("Read", "/tmp/" + cls.TOKENS["github"] + ".txt"), ("Bash", "echo " + "x" * 200), ("Bash", cls.NEAR_CUT)]
        calls += [("Bash", command) for command in cls.PASSWORDS]
        calls += [("Bash", command) for command, _ in cls.FORMS.values()]
        calls += [("Bash", command) for command in cls.KEPT]
        calls += [("Bash", "\n\n  \ngit push\nmore")]
        with tempfile.TemporaryDirectory() as folder:
            cls.labels = dict(zip(calls, step_labels(calls, folder)))

    def label(self, tool, value):
        return self.labels[(tool, value)]

    def test_every_token_kind_becomes_stars(self):
        for kind, token in self.TOKENS.items():
            with self.subTest(kind):
                self.assertEqual(self.label("Bash", f"curl -d {token} x"), "curl -d *** x")

    def test_a_token_in_a_file_path_is_masked(self):
        self.assertEqual(self.label("Read", "/tmp/" + self.TOKENS["github"] + ".txt"), "/tmp/***.txt")

    def test_passwords_keys_and_bearer_tokens_become_stars(self):
        for command, label in self.PASSWORDS.items():
            with self.subTest(command):
                self.assertEqual(self.label("Bash", command), label)

    def test_each_credential_form_is_masked_keeping_the_rest(self):
        for form, (command, label) in self.FORMS.items():
            with self.subTest(form):
                self.assertEqual(self.label("Bash", command), label)

    def test_commands_with_no_secret_are_kept_whole(self):
        for command in self.KEPT:
            with self.subTest(command):
                self.assertEqual(self.label("Bash", command), command)

    def test_a_label_starts_at_the_first_non_blank_line(self):
        self.assertEqual(self.label("Bash", "\n\n  \ngit push\nmore"), "git push")

    def test_a_long_label_is_cut_to_80_characters(self):
        label = self.label("Bash", "echo " + "x" * 200)
        self.assertEqual(len(label), 80)
        self.assertEqual(label, "echo " + "x" * 74 + "…")

    def test_a_token_near_the_cut_is_masked_whole_before_cutting(self):
        token = self.TOKENS["github"]
        label = self.label("Bash", self.NEAR_CUT)
        self.assertEqual(label, "echo " + "x" * 65 + " *** done")
        self.assertNotIn(token[:8], label)


class Whole(unittest.TestCase):
    """--whole measures the whole session, as the session-end save does; earlier reports are ordinary spans."""

    def test_keeps_earlier_telemetry_reports_and_everything_after_them(self):
        # run-twice.jsonl: /clear and chat, /renovate-prs, /telemetry, /renovate-prs, /telemetry.
        run_ = run("--whole", "--session", str(FIXTURES / "run-twice.jsonl"))
        self.assertEqual([s["name"] for s in run_["spans"]],
                         ["no skill", "renovate-prs", "telemetry", "renovate-prs-2", "telemetry-2"])
        self.assertEqual(run_["start"], "2026-10-23T09:59:00.000Z")
        # The final /telemetry's own reply (r8) is measured too.
        self.assertEqual(by_name(run_)["telemetry-2"]["turns"], 1)
        self.assertEqual(run_["end"], "2026-10-23T10:06:30.000Z")

    def test_marks_the_run_as_whole(self):
        self.assertIs(run("--whole", "--session", str(FIXTURES / "run-twice.jsonl"))["whole"], True)
        self.assertIs(run("--session", str(FIXTURES / "run-twice.jsonl"))["whole"], False)

    def test_works_from_any_folder_with_a_transcript_path(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = subprocess.run([sys.executable, str((HERE / "extract.py").resolve()), "--whole",
                                   "--session", str((FIXTURES / "spans.jsonl").resolve())],
                                  capture_output=True, encoding="utf-8", cwd=folder)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["sessionId"], "spans")


def budgeted_repo(folder, session, record="default", pointer=True):
    """A git repo under folder with a run folder holding a budget record, and session's pointer to it."""
    top = Path(folder).resolve() / "repo"
    subprocess.run(["git", "init", "-q", str(top)], check=True)
    run_dir = Path(folder).resolve() / "run"
    run_dir.mkdir()
    if record == "default":
        record = json.dumps({
            "schema": "skill-budget/v1", "skill": "build-epic", "repo": "/secret/repo", "cwd": "/secret/cwd",
            "tool": "claude", "budget_usd": 25, "warn_at": 0.9, "source": "flag", "enforced": True, "why": None,
            "phase": "winding", "stretches": [], "remote": {}, "spent_usd": 22.6, "estimated": False,
            "unpriced": [], "stale": None,
            "warnings": [{"at": "2026-12-23T01:00:00.000Z", "spent_usd": 22.6, "budget_usd": 25}],
            "stops": []})
    if record is not None:
        (run_dir / "budget.json").write_text(record, encoding="utf-8")
    if pointer:
        (top / ".git" / "skill-runs").mkdir()
        (top / ".git" / "skill-runs" / f"{session}.json").write_text(json.dumps({"runs": [str(run_dir)]}))
    return top, run_dir


class SavedBudget(unittest.TestCase):
    def saved(self, top):
        return run("--session", str(FIXTURES / "spans.jsonl"), "--cwd", str(top))

    def test_a_budgeted_run_is_saved_with_its_figures_and_no_path_or_repo_text(self):
        with tempfile.TemporaryDirectory() as folder:
            top, _ = budgeted_repo(folder, "spans")
            run_ = self.saved(top)
        self.assertEqual(run_["budgets"], [{
            "skill": "build-epic", "budget_usd": 25, "warn_at": 0.9, "enforced": True, "phase": "winding",
            "spent_usd": 22.6, "estimated": False,
            "warnings": [{"at": "2026-12-23T01:00:00.000Z", "spent_usd": 22.6, "budget_usd": 25}], "stops": []}])
        self.assertNotIn("/secret", json.dumps(run_["budgets"]))
        self.assertEqual(run_["schemaVersion"], 6)

    def test_a_session_with_no_budgeted_run_has_no_budgets_key(self):
        with tempfile.TemporaryDirectory() as folder:
            top, _ = budgeted_repo(folder, "other-session")
            self.assertNotIn("budgets", self.saved(top))

    def test_a_missing_pointer_leaves_the_field_out(self):
        with tempfile.TemporaryDirectory() as folder:
            top, _ = budgeted_repo(folder, "spans", pointer=False)
            self.assertNotIn("budgets", self.saved(top))

    def test_a_deleted_run_folder_leaves_the_field_out(self):
        with tempfile.TemporaryDirectory() as folder:
            top, run_dir = budgeted_repo(folder, "spans")
            (run_dir / "budget.json").unlink()
            run_dir.rmdir()
            self.assertNotIn("budgets", self.saved(top))

    def test_a_damaged_record_leaves_the_field_out(self):
        for text in ("{not json", "[]", '{"skill": "x"}', ""):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as folder:
                top, _ = budgeted_repo(folder, "spans", record=text)
                self.assertNotIn("budgets", self.saved(top))

    def test_a_damaged_pointer_leaves_the_field_out(self):
        with tempfile.TemporaryDirectory() as folder:
            top, _ = budgeted_repo(folder, "spans")
            (top / ".git" / "skill-runs" / "spans.json").write_text('{"runs": 3}')
            self.assertNotIn("budgets", self.saved(top))

    def test_a_folder_that_is_no_longer_a_git_repo_leaves_the_field_out(self):
        with tempfile.TemporaryDirectory() as folder:
            top, _ = budgeted_repo(folder, "spans")
            shutil.rmtree(top / ".git")
            env = {"GIT_CEILING_DIRECTORIES": str(Path(folder).resolve())}
            proc = extract("--session", str(FIXTURES / "spans.jsonl"), "--cwd", str(top), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("budgets", json.loads(proc.stdout))


class RepoAndDate(unittest.TestCase):
    def test_repo_is_the_git_top_level_of_cwd(self):
        with tempfile.TemporaryDirectory() as folder:
            top = Path(folder).resolve()
            subprocess.run(["git", "init", "-q", str(top)], check=True)
            (top / "sub").mkdir()
            run_ = run("--session", str(FIXTURES / "spans.jsonl"), "--cwd", str(top / "sub"))
        self.assertEqual(run_["repo"], str(top))

    @unittest.skipIf(os.name == "nt", "a shell-script git stub cannot run on Windows; the test above covers it there")
    def test_repo_is_in_the_os_native_form_whatever_git_prints(self):
        # Git for Windows prints C:/Users/...; a run's repo must be the same string the OS's own paths give.
        with tempfile.TemporaryDirectory() as folder:
            stub = Path(folder) / "git"
            stub.write_text('#!/bin/sh\necho "//work//dotagents/"\n')
            stub.chmod(0o755)
            env = {"PATH": folder + os.pathsep + os.environ.get("PATH", "")}
            proc = extract("--session", str(FIXTURES / "spans.jsonl"), "--cwd", str(HERE), env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["repo"], str(Path("//work/dotagents")))

    def test_repo_is_null_outside_a_repo(self):
        with tempfile.TemporaryDirectory() as folder:
            env = {"GIT_CEILING_DIRECTORIES": str(Path(folder).resolve().parent)}
            proc = extract("--session", str(FIXTURES / "spans.jsonl"), "--cwd", folder, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(json.loads(proc.stdout)["repo"])

    def test_repo_is_null_without_git(self):
        with tempfile.TemporaryDirectory() as empty:
            proc = extract("--session", str(FIXTURES / "spans.jsonl"), "--cwd", str(HERE), env={"PATH": empty})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIsNone(json.loads(proc.stdout)["repo"])

    def test_date_is_the_day_the_run_started(self):
        for args in ([], ["--whole"]):
            run_ = run(*args, "--session", str(FIXTURES / "spans.jsonl"))
            self.assertEqual(run_["date"], run_["start"][:10])
            self.assertEqual(run_["date"], "2026-10-23")


class Prices(unittest.TestCase):
    def test_a_pricing_file_of_the_wrong_shape_gives_no_prices(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "pricing.json"
            for text in ('["models"]', '{"models": []}', '{"asOf": "2030-01-01"}'):
                path.write_text(text)
                self.assertIsNone(extractor.load_pricing(path), text)
            path.write_text('{"models": {}}')
            self.assertEqual(extractor.load_pricing(path), {"models": {}})

    def test_cost_is_none_when_a_model_or_one_of_its_kinds_has_no_price(self):
        prices = {kind: 1 for kind in extractor.TOKEN_KINDS}
        tokens = {"m": dict.fromkeys(extractor.TOKEN_KINDS, 1_000_000)}
        self.assertEqual(extractor.cost(tokens, {"models": {"m": prices}}), 5.0)
        self.assertIsNone(extractor.cost(tokens, None))
        for models in ({}, {"m": 1}, {"m": {**prices, "cacheWrite1h": None}}, {"m": {**prices, "output": True}}):
            self.assertIsNone(extractor.cost(tokens, {"models": models}), models)


class DamagedLog(unittest.TestCase):
    def test_a_half_written_last_line_is_skipped(self):
        text = (FIXTURES / "spans.jsonl").read_text()
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            session.write_text(text + '{"type": "assistant", "timestamp": "2026-10-23T09:07:00.000Z", "mess')
            proc = extract("--whole", "--session", str(session))
        self.assertEqual(proc.returncode, 0, proc.stderr)
        run_ = json.loads(proc.stdout)
        self.assertEqual([s["name"] for s in run_["spans"]],
                         ["no skill", "grill-with-docs", "renovate-prs", "renovate-prs-2", "telemetry"])
        self.assertEqual(run_["spans"][-1]["end"], "2026-10-23T09:05:35.000Z")

    def damaged(self, tail):
        """extract.py --whole on a copy of the spans fixture, its subagents beside it, with tail (bytes) appended."""
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            session.write_bytes((FIXTURES / "spans.jsonl").read_bytes() + tail)
            shutil.copytree(FIXTURES / "spans", Path(folder) / "s")
            return extract("--whole", "--session", str(session))

    def assertSameRun(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["spans"], run("--whole", "--session", str(FIXTURES / "spans.jsonl"))["spans"])

    def test_a_last_line_cut_inside_a_utf8_character_is_skipped(self):
        self.assertSameRun(self.damaged(b'{"type":"user","message":{"content":"caf\xc3'))

    def test_a_line_that_is_json_but_not_an_object_is_skipped(self):
        for line in (b"123", b'"x"', b"[]", b"null"):
            with self.subTest(line=line):
                self.assertSameRun(self.damaged(line + b"\n"))

    def test_a_bad_line_anywhere_in_the_log_is_skipped(self):
        lines = (FIXTURES / "spans.jsonl").read_bytes().splitlines(keepends=True)
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            session.write_bytes(b"".join(lines[:3]) + b'{"half\n' + b"\xff\xfe\n" + b"[1]\n" + b"".join(lines[3:]))
            shutil.copytree(FIXTURES / "spans", Path(folder) / "s")
            self.assertSameRun(extract("--whole", "--session", str(session)))

    def test_a_half_written_subagent_meta_drops_only_that_subagent(self):
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            shutil.copy(FIXTURES / "spans.jsonl", session)
            shutil.copytree(FIXTURES / "spans", Path(folder) / "s")
            subagents = Path(folder) / "s" / "subagents"
            (subagents / "agent-x.meta.json").write_text('{"type":')
            (subagents / "agent-x.jsonl").write_text("")
            (subagents / "agent-y.meta.json").write_text("[]")
            proc = extract("--whole", "--session", str(session))
        self.assertSameRun(proc)
        self.assertTrue(any(s["subagents"] for s in json.loads(proc.stdout)["spans"]))

    def test_a_subagent_meta_without_its_log_does_not_stop_the_save(self):
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "s.jsonl"
            shutil.copy(FIXTURES / "spans.jsonl", session)
            shutil.copytree(FIXTURES / "spans", Path(folder) / "s")
            (Path(folder) / "s" / "subagents" / "agent-z.meta.json").write_text('{"agentType": "Explore", "toolUseId": "zz"}')
            proc = extract("--whole", "--session", str(session))
        self.assertSameRun(proc)


class Interruptions(unittest.TestCase):
    def user(self, content, **extra):
        return {"type": "user", "message": {"content": content}, **extra}

    def test_counts_what_the_human_typed_after_the_span_started(self):
        entries = [self.user("<command-name>/build-epic</command-name>"),  # starts the span
                   self.user("Keep going"),
                   self.user("Yes, approve the plan")]
        self.assertEqual(extractor.human_messages(entries), 2)

    def test_hand_backs_notifications_commands_and_tool_results_are_not_the_human(self):
        entries = [self.user("start"),
                   self.user("Another Claude session sent a message: hand-back", isMeta=True),
                   self.user("<task-notification> <task-id>a1</task-id> </task-notification>"),
                   self.user("<system-reminder> summary </system-reminder>"),
                   self.user("<command-name>/clear</command-name>"),
                   self.user("This session is being continued from a previous conversation", isCompactSummary=True),
                   self.user([{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]),
                   {"type": "assistant", "message": {"content": [{"type": "text", "text": "Keep going"}]}}]
        self.assertEqual(extractor.human_messages(entries), 0)


class ActiveTime(unittest.TestCase):
    def at(self, *minutes):
        from datetime import datetime, timedelta, timezone
        base = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)
        return [base + timedelta(minutes=m) for m in minutes]

    def test_gaps_over_fifteen_minutes_are_stalls_and_left_out(self):
        # 0-10 counts, 10-70 is a stall (laptop closed), 70-85 counts; a 15-minute gap still counts.
        self.assertEqual(extractor.active_seconds(self.at(0, 10, 70, 85)), 25 * 60)

    def test_no_moments_or_one_is_zero(self):
        self.assertEqual(extractor.active_seconds([]), 0)
        self.assertEqual(extractor.active_seconds(self.at(5)), 0)

    def test_agents_at_once_gives_the_peak_and_the_average_while_any_ran(self):
        a, b, c, d = self.at(0, 10, 20, 30)
        # One alone 0-10, two at once 10-20, one alone 20-30: average 4/3 over 30 busy minutes.
        self.assertEqual(extractor.at_once([(a, c), (b, d)]), {"peak": 2, "average": 1.33})

    def test_agents_at_once_leaves_idle_time_out_of_the_average(self):
        a, b, c, d = self.at(0, 10, 50, 60)
        self.assertEqual(extractor.at_once([(a, b), (c, d)]), {"peak": 1, "average": 1.0})

    def test_no_subagents_is_none(self):
        self.assertIsNone(extractor.at_once([]))

    def test_a_wait_on_the_human_ends_a_stretch_at_any_length(self):
        # Work 0-10, the human answers at 12 (a 2-minute wait), work 12-20, then an overnight wait answered at 620.
        intervals, waits = extractor.timeline(self.at(0, 10, 12, 20, 620, 625), self.at(12, 620))
        self.assertEqual(intervals, [tuple(self.at(0, 10)), tuple(self.at(12, 20)), tuple(self.at(620, 625))])
        self.assertEqual(waits, [(self.at(12)[0], 120), (self.at(620)[0], 600 * 60)])
        self.assertEqual(extractor.active_seconds(self.at(0, 10, 12, 20, 620, 625), self.at(12, 620)), 23 * 60)

    def test_a_subagent_working_through_the_wait_shortens_it(self):
        # The orchestrator asks at 10, a subagent logs at 15, the human answers at 30: only 15 minutes are a wait.
        intervals, waits = extractor.timeline(self.at(0, 10, 15, 30, 40), self.at(30))
        self.assertEqual(waits, [(self.at(30)[0], 15 * 60)])
        self.assertEqual(intervals, [tuple(self.at(0, 15)), tuple(self.at(30, 40))])

    def test_answers_are_typed_messages_and_question_results(self):
        def entry(t, **kw):
            return {"timestamp": f"2026-11-10T09:{t:02d}:00.000Z", **kw}
        entries = [entry(0, type="user", message={"content": "/build-epic"}),  # starts the span: not an answer
                   entry(1, type="assistant", message={"content": [
                       {"type": "tool_use", "id": "q1", "name": "AskUserQuestion", "input": {}}]}),
                   entry(5, type="user", message={"content": [{"type": "tool_result", "tool_use_id": "q1"}]}),
                   entry(6, type="user", message={"content": [{"type": "tool_result", "tool_use_id": "other"}]}),
                   entry(7, type="user", message={"content": "<task-notification>done</task-notification>"}),
                   entry(9, type="user", message={"content": "Keep going"})]
        self.assertEqual(extractor.answers(entries), self.at(5, 9))


def at(second):
    return f"2026-12-20T09:{second // 60:02d}:{second % 60:02d}.000Z"


def said(second, content):
    return {"type": "user", "timestamp": at(second), "message": {"content": content}}


def reply(second, *calls, out=1):
    """One API call by the model using `out` output tokens; calls are (id, tool, input)."""
    return {"type": "assistant", "timestamp": at(second), "requestId": f"r{second}-{out}", "message": {
        "model": "claude-opus-5-5", "usage": {"output_tokens": out},
        "content": [{"type": "tool_use", "id": i, "name": n, "input": given} for i, n, given in calls]}}


def answered(second, call_id):
    return said(second, [{"type": "tool_result", "tool_use_id": call_id}])


def loaded(second, name):
    return said(second, [{"type": "text", "text": f"Base directory for this skill: /s/{name}"}])


def outputs(found):
    """(the orchestrator's output tokens, {description: output tokens}) of a --spend report."""
    def out(tokens):
        return sum(t["output"] for t in tokens.values())
    return out(found["tokensByModel"]), {a["description"]: out(a["tokensByModel"]) for a in found["subagents"]}


class Live(unittest.TestCase):
    """--spend and --now, read while the session is going."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.session = self.folder / "live.jsonl"

    def write(self, entries, agents=(), tail=""):
        """The session's log, then agents as (name, the call that started it, its entries or None for no log yet)."""
        self.session.write_text("".join(json.dumps(e) + "\n" for e in entries) + tail)
        subagents = self.folder / "live" / "subagents"
        subagents.mkdir(parents=True, exist_ok=True)
        for name, call_id, log in agents:
            (subagents / f"agent-{name}.meta.json").write_text(
                json.dumps({"toolUseId": call_id, "description": name, "agentType": "general-purpose"}))
            if log is not None:
                (subagents / f"agent-{name}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in log) + tail)

    def read(self, *args, session=None):
        proc = extract("--session", str(session or self.session), *args)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_spend_over_a_finished_spans_window_gives_that_spans_tokens(self):
        checked = 0
        for name in ("spans", "run-twice", "model-invoked", "roles", "steps"):
            session = FIXTURES / f"{name}.jsonl"
            spans = self.read("--whole", session=session)["spans"]
            for span, after in zip(spans, spans[1:] + [None]):
                # A span whose subagent outlives it ends inside the next one: that window holds both.
                if after and span["end"] > after["start"]:
                    continue
                with self.subTest(fixture=name, span=span["name"]):
                    found = self.read("--spend", "--since", span["start"], "--until", span["end"], session=session)
                    total = {}
                    for tokens in [found["tokensByModel"]] + [a["tokensByModel"] for a in found["subagents"]]:
                        extractor.add(total, tokens)
                    self.assertEqual(total, span["tokensByModel"])
                    self.assertEqual(found["subagents"], [{k: a[k] for k in ("description", "role", "tokensByModel")}
                                                          for a in span["subagents"]])
                    self.assertEqual((found["sessionId"], found["tokens"]), (name, True))
                    checked += 1
        self.assertGreater(checked, 5)

    def test_spend_names_the_current_session_by_default(self):
        project = self.folder / ".claude" / "projects" / "p"
        project.mkdir(parents=True)
        (project / "live.jsonl").write_text(json.dumps(reply(1, out=7)) + "\n")
        proc = extract("--spend", "--cwd", str(FIXTURES),
                       env={"CLAUDE_CODE_SESSION_ID": "live", "HOME": str(self.folder)})
        self.assertEqual(outputs(json.loads(proc.stdout)), (7, {}))

    def test_a_running_subagent_counts_what_its_log_holds_so_far(self):
        self.write([reply(1, ("a", "Agent", {}), out=2), reply(2, ("b", "Agent", {}), out=3)],
                   [("review: one", "a", [reply(3, out=40)]), ("fix: two", "b", None)],
                   tail='{"type": "assistant", "mess')
        found = self.read("--spend")
        self.assertEqual(outputs(found), (5, {"review: one": 40, "fix: two": 0}))
        self.assertEqual({a["description"]: a["role"] for a in found["subagents"]},
                         {"review: one": "review", "fix: two": "fix"})

    def test_a_subagent_counts_whole_when_started_in_the_window_and_not_at_all_when_started_before(self):
        self.write([reply(1, ("a", "Agent", {}), out=1), answered(2, "a"),
                    reply(10, ("b", "Agent", {}), out=2), reply(20, out=4)],
                   [("early", "a", [reply(12, out=100)]),
                    ("inside", "b", [reply(11, out=200), reply(50, ("c", "Agent", {}), out=300)]),
                    ("nested", "c", [reply(60, out=400)])])
        self.assertEqual(outputs(self.read("--spend", "--since", at(10), "--until", at(15))),
                         (2, {"inside": 500, "nested": 400}))

    def test_now_names_the_outer_skill_while_a_skill_it_loaded_runs(self):
        self.write([said(0, "hi"), reply(1), said(5, "<command-name>/build-epic</command-name>"),
                    loaded(5, "build-epic"), reply(6, ("s", "Skill", {"skill": "review-pr"})), loaded(7, "review-pr"),
                    reply(8)])
        self.assertEqual(self.read("--now", "--skill", "build-epic"),
                         {"sessionId": "live", "start": at(0), "skill": "build-epic", "skillStart": at(5)})
        never = self.read("--now", "--skill", "review-pr")
        self.assertEqual((never["skill"], never["skillStart"]), ("build-epic", None))
        self.assertIsNone(self.read("--now")["skillStart"])

    def test_now_gives_the_start_of_the_skills_last_stretch(self):
        found = self.read("--now", "--skill", "renovate-prs", session=FIXTURES / "spans.jsonl")
        self.assertEqual(found["skillStart"], "2026-10-23T09:05:00.000Z")

    def test_now_finds_the_start_of_a_skill_the_model_started(self):
        session = FIXTURES / "model-invoked.jsonl"
        found = self.read("--now", "--skill", "renovate-prs", session=session)
        self.assertEqual((found["skill"], found["skillStart"]), ("renovate-prs", "2026-10-23T11:00:03.000Z"))

    def test_an_earlier_telemetry_report_cuts_neither_mode(self):
        session = FIXTURES / "run-twice.jsonl"
        whole = self.read("--whole", session=session)["spans"]
        total = {}
        for span in whole:
            extractor.add(total, span["tokensByModel"])
        found = self.read("--spend", session=session)
        spent = {}
        for tokens in [found["tokensByModel"]] + [a["tokensByModel"] for a in found["subagents"]]:
            extractor.add(spent, tokens)
        self.assertEqual(spent, total)
        self.assertEqual(self.read("--now", session=session)["start"], whole[0]["start"])

    def test_a_time_without_a_zone_is_refused(self):
        for bad in ("2026-12-20T09:00:00", "yesterday"):
            proc = extract("--spend", "--since", bad, "--session", str(FIXTURES / "spans.jsonl"))
            self.assertEqual(proc.returncode, 2)
            self.assertIn("not an ISO 8601 time with a zone", proc.stderr)


if __name__ == "__main__":
    unittest.main()
