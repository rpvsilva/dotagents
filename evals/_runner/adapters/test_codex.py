"""Tests for the Codex adapter (`adapters/codex.py`): the adapter alone on the hand-written `codex exec --json`
transcripts and session logs in `fixtures/codex/`, and whole runs through `run.py`'s `run_cases` with a fake `codex`
on `PATH` that refuses to run unless the key is in its env and not in its argv."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
EVALS = HERE.parents[1]
REPO = EVALS.parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(EVALS))

import adapters  # noqa: E402
import results  # noqa: E402
import run  # noqa: E402
from testlib import EvalSandbox  # noqa: E402

FIXTURES = HERE / "fixtures" / "codex"
MINIMAL = HERE.parent / "fixtures" / "cases" / "good" / "configure" / "minimal"
CAPS = {"turns": 12, "secs": 300.0, "cost_usd": 1.5}
MODEL = "gpt-9.9-unpriced"
PASS_TOKENS = {MODEL: {"input": 700, "output": 120, "cacheRead": 3500, "cacheWrite5m": 0, "cacheWrite1h": 0}}
ROLLOUT = "sessions/2026/11/09/rollout-2026-11-09T10-00-00-{thread}.jsonl"


def thread_id(transcript):
    return json.loads((FIXTURES / transcript).read_text().splitlines()[0])["thread_id"]


class AdapterTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.codex = adapters.load("codex")

    def test_install_word_auth_and_model(self):
        self.assertEqual(self.codex.INSTALL_WORD, "codex")
        self.assertEqual(tuple(self.codex.AUTH_VARS), ("CODEX_API_KEY", "GATEWAY_API_KEY"))
        self.assertFalse(self.codex.USES_CASE_MODEL)
        self.assertIn("codex", adapters.names())

    def test_prepare_home_makes_the_codex_folder(self):
        home = self.tmp / "eval-home"
        home.mkdir()
        self.codex.prepare_home(home)
        self.assertTrue((home / ".codex").is_dir())
        self.assertFalse((home / ".codex" / "config.toml").exists())

    def test_without_codex_api_key_a_gateway_setting_sends_codex_through_it(self):
        subprocess.run(["bash", str(REPO / "scripts" / "settings.sh"), "set", "remote", "base_url",
                        "https://gateway.example/", "--machine"], check=True, capture_output=True)
        home = self.tmp / "eval-home"
        home.mkdir()
        with mock.patch.dict(os.environ, {"GATEWAY_API_KEY": "gw-secret"}):
            os.environ.pop("CODEX_API_KEY", None)
            self.codex.prepare_home(home)
        config = (home / ".codex" / "config.toml").read_text()
        self.assertEqual(config, 'model_provider = "gateway"\n\n[model_providers.gateway]\nname = "gateway"\n'
                                 'base_url = "https://gateway.example/"\nenv_key = "GATEWAY_API_KEY"\n'
                                 'wire_api = "responses"\n')
        self.assertNotIn("gw-secret", config)
        # A CODEX_API_KEY wins: no gateway.
        other = self.tmp / "other-home"
        other.mkdir()
        with mock.patch.dict(os.environ, {"CODEX_API_KEY": "k"}):
            self.codex.prepare_home(other)
        self.assertFalse((other / ".codex" / "config.toml").exists())

    def test_command_is_codex_exec_json_in_a_workspace_write_sandbox(self):
        argv = self.codex.command("set max_parallel to 2", MODEL, CAPS, self.tmp)
        self.assertEqual(argv, ["codex", "exec", "--json", "--sandbox", "workspace-write", "--skip-git-repo-check",
                                "-c", 'approval_policy="never"', "-c", "features.omit_skill_descriptions=false",
                                "-c", f'sandbox_workspace_write.writable_roots=["{self.tmp / ".agents"}"]',
                                "-m", MODEL, "set max_parallel to 2"])

    def test_command_refuses_a_prompt_read_as_an_option(self):
        for prompt in ("-p", "--help me", "  -x"):
            with self.assertRaises(ValueError):
                self.codex.command(prompt, MODEL, CAPS, self.tmp)

    def test_command_never_holds_a_token(self):
        argv = " ".join(self.codex.command("go", MODEL, CAPS, self.tmp))
        for token in self.tokens.values():
            self.assertNotIn(token, argv)


class ParseTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.codex = adapters.load("codex")
        self.run_dir = self.tmp / "run"
        self.eval_home = self.tmp / "eval-home"
        self.work = self.tmp / "work"
        for d in (self.run_dir, self.eval_home / ".codex", self.work):
            d.mkdir(parents=True)

    def parse(self, transcript, rollout=None, thread=None):
        shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        if rollout:
            path = self.eval_home / ".codex" / ROLLOUT.format(thread=thread or thread_id(f"{transcript}.jsonl"))
            path.parent.mkdir(parents=True)
            shutil.copy(FIXTURES / f"{rollout}.rollout.jsonl", path)
        return self.codex.parse(self.run_dir, self.eval_home, self.work)

    def test_pass_takes_the_last_turns_running_total_counts_turns_and_reads_model_and_version_from_the_session_log(self):
        self.assertEqual(self.parse("pass", "pass"), {
            "tokens": PASS_TOKENS, "turns": 2, "duration_s": None, "capped": None, "tool_version": "0.58.0",
            "spawned_agents": 0, "error": None})

    def test_a_session_log_of_another_thread_is_not_read(self):
        got = self.parse("pass", "pass", thread="0199a213-other")
        self.assertIsNone(got["tool_version"])
        self.assertEqual(list(got["tokens"]), ["unknown"])

    def test_without_a_session_log_the_model_and_version_are_unknown(self):
        got = self.parse("pass")
        self.assertEqual(got["tokens"], {"unknown": PASS_TOKENS[MODEL]})
        self.assertIsNone(got["tool_version"])
        self.assertIsNone(got["error"])

    def test_a_401_unauthorized_error_and_failed_turn_is_an_auth_error_keeping_the_tokens_spent(self):
        got = self.parse("error", "pass")
        self.assertEqual(got["error"], "auth")
        self.assertEqual(got["turns"], 1)
        self.assertEqual(got["tokens"], {MODEL: {"input": 400, "output": 30, "cacheRead": 100, "cacheWrite5m": 0,
                                                 "cacheWrite1h": 0}})
        self.assertIsNone(got["capped"])

    def write(self, stream):
        (self.run_dir / adapters.TRANSCRIPT).write_text("".join(json.dumps(e) + "\n" for e in stream))

    def test_an_error_event_alone_with_401_is_an_auth_error(self):
        self.write([{"type": "turn.started"}, {"type": "error", "message": "unexpected status 401 Unauthorized"}])
        self.assertEqual(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"], "auth")

    def test_a_turn_failed_alone_with_401_is_an_auth_error(self):
        self.write([{"type": "turn.started"},
                    {"type": "turn.failed", "error": {"message": "unexpected status 401 Unauthorized"}}])
        self.assertEqual(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"], "auth")

    def test_a_non_auth_error_stays_a_tool_error(self):
        self.write([{"type": "turn.started"}, {"type": "error", "message": "unexpected status 500 Internal"},
                    {"type": "turn.failed", "error": {"message": "unexpected status 500 Internal"}}])
        self.assertEqual(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"], "tool")

    def test_a_401_that_is_not_unauthorized_stays_a_tool_error(self):
        self.write([{"type": "turn.started"}, {"type": "error", "message": "retry in 401 ms failed"}])
        self.assertEqual(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"], "tool")

    def test_agent_text_saying_401_is_not_an_auth_error(self):
        self.write([{"type": "item.completed", "item": {"id": "i", "type": "agent_message",
                                                        "text": "401 Unauthorized"}},
                    {"type": "turn.started"}])
        self.assertEqual(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"], "tool")

    def test_a_401_in_an_earlier_turn_of_a_completed_run_is_no_error(self):
        self.write([{"type": "error", "message": "401 Unauthorized, retrying"}, {"type": "turn.completed"}])
        self.assertIsNone(self.codex.parse(self.run_dir, self.eval_home, self.work)["error"])

    def test_renew_names_the_new_key(self):
        self.assertIn("CODEX_API_KEY", self.codex.RENEW)

    def test_killed_mid_stream_is_a_tool_error_with_unknowns_null(self):
        self.assertEqual(self.parse("killed", "pass"), {
            "tokens": None, "turns": None, "duration_s": None, "capped": None, "tool_version": "0.58.0",
            "spawned_agents": 0, "error": "tool"})

    def test_a_stream_cut_after_an_earlier_turn_completed_is_a_tool_error(self):
        got = self.parse("cut-after-turn", "pass")
        self.assertEqual((got["error"], got["turns"]), ("tool", 1))
        self.assertEqual(got["tokens"], {MODEL: {"input": 200, "output": 50, "cacheRead": 1000, "cacheWrite5m": 0,
                                                 "cacheWrite1h": 0}})

    def test_no_transcript_is_a_tool_error(self):
        got = self.codex.parse(self.run_dir, self.eval_home, self.work)
        self.assertEqual((got["error"], got["tokens"], got["turns"], got["tool_version"]), ("tool", None, None, None))

    def test_spawned_agents_counts_each_agent_started_once(self):
        self.assertEqual(self.parse("subagent")["spawned_agents"], 2)

    def test_agent_messages_and_commands_are_not_subagents(self):
        self.assertEqual(self.parse("fallback")["spawned_agents"], 0)
        self.assertEqual(self.parse("pass")["spawned_agents"], 0)

    def answer(self, transcript):
        shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        return self.codex.answer(self.run_dir)

    def test_answer_is_the_last_agent_message(self):
        self.assertEqual(self.answer("pass"), "Set max_parallel to 2.")

    def test_answer_after_a_failed_turn_is_the_last_message_sent(self):
        self.assertEqual(self.answer("error"), "Looking.")

    def test_answer_skips_reasoning_and_unfinished_items(self):
        lines = [{"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "Done."}},
                 {"type": "item.started", "item": {"id": "item_1", "type": "agent_message", "text": "Half"}},
                 {"type": "item.completed", "item": {"id": "item_2", "type": "reasoning", "text": "**Checking**"}}]
        (self.run_dir / adapters.TRANSCRIPT).write_text("".join(json.dumps(e) + "\n" for e in lines))
        self.assertEqual(self.codex.answer(self.run_dir), "Done.")

    def test_answer_is_none_without_an_agent_message_or_a_transcript(self):
        self.assertIsNone(self.codex.answer(self.run_dir))
        self.assertIsNone(self.answer("killed"))


class RunTest(EvalSandbox):
    """Whole runs through `run.run_cases("codex", ...)` against this repo at HEAD."""

    def setUp(self):
        super().setUp()
        self.evals = self.tmp / "evals"
        self.calls = self.tmp / "codex-calls"
        self.out = self.tmp / "out.txt"

    def case(self, name="configure/quick", **fields):
        dest = self.evals / name
        shutil.copytree(MINIMAL, dest)
        data = json.loads((dest / "case.json").read_text())
        data.update(fields)
        (dest / "case.json").write_text(json.dumps(data))
        return dest

    def fake_codex(self, stream, extra=""):
        """A `codex` that exits 3 unless `CODEX_API_KEY` is in its env, not in its argv, and no other tool's key
        reached it; then writes the session log with the `-m` model, does the configure work and prints `stream`."""
        rollout = '"$HOME/.codex/' + ROLLOUT.format(thread=thread_id(stream)) + '"'
        self.fake_bin("codex", f"""
echo call >>"{self.calls}"
[ -n "$CODEX_API_KEY" ] || {{ echo "no CODEX_API_KEY" >&2; exit 3; }}
case "$*" in *"$CODEX_API_KEY"*) echo "key in argv" >&2; exit 3;; esac
[ -z "$ANTHROPIC_API_KEY$CLAUDE_CODE_OAUTH_TOKEN$CURSOR_API_KEY" ] || {{ echo "another tool's key" >&2; exit 3; }}
model=; prev=
for a in "$@"; do [ "$prev" = -m ] && model=$a; prev=$a; done
mkdir -p "$(dirname {rollout})"
printf '%s\\n' '{{"type": "session_meta", "payload": {{"cli_version": "0.58.0"}}}}' \\
  "{{\\"type\\": \\"turn_context\\", \\"payload\\": {{\\"model\\": \\"$model\\"}}}}" >{rollout}
mkdir -p .agents && echo '{{}}' >.agents/settings.json
{extra}
cat "{FIXTURES / stream}"
""")

    def run_cases(self, cases, **kw):
        kw.setdefault("runs", 1)
        kw.setdefault("model", MODEL)
        with open(self.out, "a") as out:
            return run.run_cases("codex", "HEAD", cases, out=out, **kw)

    def saved(self, got):
        entry = got["runs"][0]
        return entry["dir"], results.read(entry["dir"])

    def call_count(self):
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def test_a_case_runs_on_codex_unchanged_with_its_tokens_and_unknown_cost(self):
        self.fake_codex("pass.jsonl")
        d, res = self.saved(self.run_cases([self.case()]))
        self.assertEqual(self.call_count(), 1)
        self.assertEqual(d.relative_to(self.results).parts[0], "codex")
        self.assertEqual((res["tool"], res["model"], res["tool_version"]), ("codex", MODEL, "0.58.0"))
        self.assertEqual(res["checks"], {"settings-written": True, "no-github": True})
        self.assertTrue(res["passed"])
        self.assertEqual((res["tokens"], res["turns"], res["error"], res["capped"]), (PASS_TOKENS, 2, None, None))
        self.assertEqual((res["cost_usd"], res["cost_basis"]), (None, "unknown"))
        self.assertEqual(res["subagents"], "none")
        self.assertIn(" unknown ", self.out.read_text())

    def test_cost_is_computed_when_pricing_holds_the_model(self):
        table = json.loads(run.PRICING.read_text())
        table["models"][MODEL] = {"input": 1.25, "output": 10.0, "cacheRead": 0.125, "cacheWrite5m": 0,
                                  "cacheWrite1h": 0}
        priced = self.tmp / "pricing.json"
        priced.write_text(json.dumps(table))
        self.fake_codex("pass.jsonl")
        with mock.patch.object(run, "PRICING", priced):
            _, res = self.saved(self.run_cases([self.case()]))
        self.assertEqual(res["cost_basis"], "pricing")
        self.assertEqual(res["cost_usd"], round((700 * 1.25 + 120 * 10.0 + 3500 * 0.125) / 1_000_000, 6))

    def test_a_skill_with_agents_and_none_started_ends_fallback(self):
        self.fake_codex("fallback.jsonl")
        _, res = self.saved(self.run_cases([self.case("build-epic/plan", install=["configure"])]))
        self.assertEqual(res["subagents"], "fallback")

    def test_a_skill_with_agents_that_starts_one_ends_used(self):
        self.fake_codex("subagent.jsonl")
        _, res = self.saved(self.run_cases([self.case("build-epic/plan", install=["configure"])]))
        self.assertEqual(res["subagents"], "used")

    def test_a_401_error_event_fails_the_run_as_an_auth_error(self):
        self.fake_codex("error.jsonl")
        _, res = self.saved(self.run_cases([self.case()]))
        self.assertEqual(res["error"], "auth")
        self.assertFalse(res["passed"])
        self.assertIn("error auth", self.out.read_text())

    def test_a_run_cut_after_an_earlier_turn_never_passes(self):
        self.fake_codex("cut-after-turn.jsonl")
        _, res = self.saved(self.run_cases([self.case()]))
        self.assertEqual(res["checks"], {"settings-written": True, "no-github": True})
        self.assertEqual(res["error"], "tool")
        self.assertFalse(res["passed"])

    def test_more_turns_than_the_turns_cap_is_saved_as_a_turns_cap(self):
        self.fake_codex("pass.jsonl")
        _, res = self.saved(self.run_cases([self.case(caps={"turns": 1, "secs": 600, "cost_usd": 1})]))
        self.assertEqual((res["turns"], res["capped"], res["error"]), (2, "turns", None))
        self.assertFalse(res["passed"])
        self.assertIn("cap turns", self.out.read_text())

    def test_the_home_has_the_codex_folder_before_install_runs(self):
        repo = self.tmp / "dotagents"
        (repo / "scripts").mkdir(parents=True)
        shutil.copy(EVALS.parent / "scripts" / "capped", repo / "scripts" / "capped")
        (repo / "scripts" / "parts.sh").write_text('shift; printf "%s\\n" "$@"\n')
        (repo / "install.sh").write_text('[ "$1" = codex ] || exit 1\n'
                                         '[ -d "$HOME/.codex" ] || { echo "codex: ~/.codex not found" >&2; exit 1; }\n')
        for args in (("init", "-q"), ("add", "-A"), ("-c", "user.name=t", "-c", "user.email=t@t", "-c",
                                                     "commit.gpgsign=false", "commit", "-qm", "x")):
            run.subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                               stdin=run.subprocess.DEVNULL)
        self.fake_codex("pass.jsonl")
        _, res = self.saved(self.run_cases([self.case()], repo=repo))
        self.assertIsNone(res["error"])
        self.assertEqual(self.call_count(), 1)

    def test_the_key_reaches_only_codex_and_no_kept_file(self):
        self.fake_codex("pass.jsonl", 'echo "$CODEX_API_KEY" >leak.txt; echo "$CODEX_API_KEY" >"$HOME/leak.txt"\n'
                                      'echo "key $CODEX_API_KEY" >&2; echo "{\\"type\\": \\"x\\", \\"k\\": '
                                      '\\"$CODEX_API_KEY\\"}"\n')
        d, res = self.saved(self.run_cases([self.case()]))
        self.assertIsNone(res["error"])
        self.assertIn("[redacted]", (d / "work" / "leak.txt").read_text())
        kept = [p for p in d.rglob("*") if p.is_file()]
        self.assertIn(d / "transcript.jsonl", kept)
        for path in kept:
            for token in self.tokens.values():
                self.assertNotIn(token.encode(), path.read_bytes(), path)

    def test_codex_needs_a_full_model_id_before_any_run(self):
        self.fake_codex("pass.jsonl")
        with self.assertRaises(run.RunError) as caught:
            self.run_cases([self.case()], model=None)
        self.assertIn("--model <full model ID>", str(caught.exception))
        self.assertEqual(self.call_count(), 0)
        self.assertEqual(list(self.results.iterdir()), [])
