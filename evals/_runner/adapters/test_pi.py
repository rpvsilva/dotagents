"""Tests for the Pi adapter (`adapters/pi.py`), on the hand-written JSON event streams in `fixtures/pi/` (shaped as
pi 1.9.1 prints them), and through `run.py` with a fake `pi` on `PATH`."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent
EVALS = RUNNER.parent
REPO = EVALS.parent
sys.path.insert(0, str(RUNNER))
sys.path.insert(0, str(EVALS))

import adapters  # noqa: E402
import results  # noqa: E402
import run  # noqa: E402
from testlib import EvalSandbox  # noqa: E402

FIXTURES = HERE / "fixtures" / "pi"
MINIMAL = RUNNER / "fixtures" / "cases" / "good" / "configure" / "minimal"
CAPS = {"turns": 12, "secs": 300.0, "cost_usd": 1.5}
MODEL = "qwen3-8-27b"
URL = "https://gateway.example/v1"


def settings(*args):
    subprocess.run(["bash", str(REPO / "scripts" / "settings.sh"), *args], check=True, capture_output=True)


class AdapterTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.pi = adapters.load("pi")
        self.eval_home = self.tmp / "eval-home"
        self.eval_home.mkdir()

    def agent(self, *parts):
        return self.eval_home.joinpath(".pi", "agent", *parts)

    def test_installs_for_pi_and_needs_a_model_given(self):
        self.assertEqual(self.pi.INSTALL_WORD, "pi")
        self.assertFalse(self.pi.USES_CASE_MODEL)
        self.assertEqual(tuple(self.pi.AUTH_VARS), ("GATEWAY_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"))
        self.assertIn("GATEWAY_API_KEY", self.pi.RENEW)

    def test_prepare_home_without_settings_or_pi_subagents_makes_only_the_folder(self):
        self.pi.prepare_home(self.eval_home)
        self.assertTrue(self.agent().is_dir())
        self.assertEqual(list(self.agent().iterdir()), [])

    def test_prepare_home_writes_the_gateway_from_the_remote_settings(self):
        settings("set", "remote", "base_url", URL, "--machine")
        settings("set", "remote", "gateway_api", "anthropic", "--machine")
        settings("set", "remote", "model", "qwen3-8-27b", "--machine")
        self.pi.prepare_home(self.eval_home)
        got = json.loads(self.agent("models.json").read_text())
        self.assertEqual(got, {"providers": {"gateway": {
            "name": "gateway", "baseUrl": URL, "api": "anthropic-messages", "apiKey": "$GATEWAY_API_KEY",
            "models": [{"id": "qwen3-8-27b"}]}}})
        for token in self.tokens.values():
            self.assertNotIn(token, self.agent("models.json").read_text())

    def test_the_gateway_api_defaults_to_openai_chat(self):
        settings("set", "remote", "base_url", URL, "--machine")
        self.pi.prepare_home(self.eval_home)
        provider = json.loads(self.agent("models.json").read_text())["providers"]["gateway"]
        self.assertEqual((provider["api"], provider["models"]), ("openai-completions", [{"id": "default"}]))

    def test_prepare_home_copies_this_machines_pi_subagents(self):
        source = self.home / ".pi" / "agent"
        (source / "npm" / "node_modules" / "pi-subagents").mkdir(parents=True)
        (source / "npm" / "node_modules" / "pi-subagents" / "index.ts").write_text("export default 1;\n")
        (source / "settings.json").write_text(json.dumps({"theme": "dark", "packages": ["npm:other", "npm:pi-subagents@0.90.0"]}))
        self.pi.prepare_home(self.eval_home)
        self.assertEqual(self.agent("npm", "node_modules", "pi-subagents", "index.ts").read_text(), "export default 1;\n")
        self.assertEqual(json.loads(self.agent("settings.json").read_text()), {"packages": ["npm:pi-subagents@0.90.0"]})

    def test_prepare_home_skips_pi_subagents_not_listed_or_not_installed(self):
        source = self.home / ".pi" / "agent"
        (source / "npm" / "node_modules" / "pi-subagents").mkdir(parents=True)
        (source / "settings.json").write_text(json.dumps({"packages": ["npm:other"]}))
        self.pi.prepare_home(self.eval_home)
        self.assertFalse(self.agent("npm").exists())
        shutil.rmtree(source / "npm")
        (source / "settings.json").write_text(json.dumps({"packages": [{"source": "npm:pi-subagents"}]}))
        self.pi.prepare_home(self.eval_home)
        self.assertFalse(self.agent("npm").exists())
        self.assertFalse(self.agent("settings.json").exists())

    def test_command_is_headless_pi_with_json_events(self):
        argv = self.pi.command("set max_parallel to 2", MODEL, CAPS, self.tmp / "work")
        self.assertEqual(argv, ["pi", "-p", "--mode", "json", "--model", MODEL, "set max_parallel to 2"])

    def test_command_goes_through_the_gateway_when_one_is_set(self):
        settings("set", "remote", "base_url", URL, "--machine")
        argv = self.pi.command("go", MODEL, CAPS, self.tmp / "work")
        self.assertEqual(argv, ["pi", "-p", "--mode", "json", "--provider", "gateway", "--model", MODEL, "go"])

    def test_command_never_holds_a_key(self):
        argv = self.pi.command("go", MODEL, CAPS, self.tmp)
        self.assertNotIn("--api-key", argv)
        for token in self.tokens.values():
            self.assertNotIn(token, " ".join(argv))

    def test_command_refuses_a_prompt_read_as_an_option(self):
        for prompt in ("-p", "--help me", "  -x"):
            with self.assertRaises(ValueError):
                self.pi.command(prompt, MODEL, CAPS, self.tmp)


class ParseTest(EvalSandbox):
    def setUp(self):
        super().setUp()
        self.pi = adapters.load("pi")
        self.run_dir = self.tmp / "run"
        self.run_dir.mkdir()

    def parse(self, transcript=None):
        if transcript:
            shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        return self.pi.parse(self.run_dir, self.tmp / "eval-home", self.tmp / "work")

    def answer(self, transcript=None):
        if transcript:
            shutil.copy(FIXTURES / f"{transcript}.jsonl", self.run_dir / adapters.TRANSCRIPT)
        return self.pi.answer(self.run_dir)

    def test_pass_counts_turns_tokens_by_model_and_subagents(self):
        self.assertEqual(self.parse("pass"), {
            "tokens": {"qwen3-8-27b": {"input": 55, "output": 23, "cacheRead": 507, "cacheWrite5m": 10, "cacheWrite1h": 0},
                       "claude-sonnet-5-5": {"input": 1, "output": 1, "cacheRead": 0, "cacheWrite5m": 0, "cacheWrite1h": 0}},
            "turns": 5, "duration_s": None, "capped": None, "tool_version": None, "spawned_agents": 3, "error": None})

    def test_a_run_whose_retries_all_failed_is_a_tool_error(self):
        got = self.parse("retry-failed")
        self.assertEqual((got["error"], got["turns"]), ("tool", None))

    def test_an_error_naming_http_401_is_an_auth_error(self):
        self.assertEqual(self.parse("auth")["error"], "auth")

    def test_a_retry_that_recovers_is_no_error_and_its_failed_call_no_turn(self):
        got = self.parse("recovered")
        self.assertEqual((got["error"], got["turns"]), (None, 1))

    def test_a_stream_cut_before_it_settled_is_a_tool_error(self):
        got = self.parse("cut")
        self.assertEqual((got["error"], got["turns"]), ("tool", 1))

    def test_no_transcript_is_a_tool_error(self):
        got = self.parse()
        self.assertEqual((got["error"], got["turns"], got["tokens"], got["spawned_agents"]), ("tool", None, None, 0))

    def test_answer_is_the_last_assistant_message_with_text(self):
        self.assertEqual(self.answer("pass"), "Done: max_parallel is 2 in this repo.")
        self.assertEqual(self.answer("cut"), "Reading the configure skill.")

    def test_answer_joins_a_messages_text_parts(self):
        lines = [l for l in (FIXTURES / "pass.jsonl").read_text().splitlines()
                 if '"stopReason": "stop"' not in l]
        (self.run_dir / adapters.TRANSCRIPT).write_text("\n".join(lines) + "\n")
        self.assertEqual(self.answer(), "Done: max_parallel is 2.")

    def test_answer_is_none_without_an_assistant_message_or_a_transcript(self):
        self.assertIsNone(self.answer())
        self.assertIsNone(self.answer("retry-failed"))


class RunTest(EvalSandbox):
    """`run.py --tool pi` on an unchanged case, with a fake `pi` that writes the setting the case's check looks for and
    prints a fixture stream."""

    def setUp(self):
        super().setUp()
        self.evals = self.tmp / "evals"
        self.seen = self.tmp / "seen"
        self.out = self.tmp / "out.txt"
        self.case = self.evals / "configure" / "quick"
        shutil.copytree(MINIMAL, self.case)

    def fake_pi(self, stream, extra=""):
        self.fake_bin("pi", f'printf "%s\\n" "$@" >"{self.seen}.argv"\n'
                            f'{{ pwd; echo "$GATEWAY_API_KEY"; echo "$CURSOR_API_KEY"; echo "$CODEX_API_KEY"; '
                            f'test -d "$HOME/.pi/agent" && echo pi-dir; }} >"{self.seen}"\n'
                            "mkdir -p .agents && echo '{}' >.agents/settings.json\n"
                            f'{extra}\ncat "{FIXTURES / stream}"\n')

    def run_cases(self, model=MODEL):
        with open(self.out, "a") as out:
            got = run.run_cases("pi", "HEAD", [self.case], runs=1, model=model, out=out)
        entry = got["runs"][0]
        return entry["dir"], results.read(entry["dir"])

    def test_a_passing_run_saves_its_tokens_and_turns(self):
        self.fake_pi("pass.jsonl")
        d, res = self.run_cases()
        self.assertEqual(d.relative_to(self.results).parts[0], "pi")
        self.assertEqual((res["tool"], res["model"]), ("pi", MODEL))
        self.assertTrue(res["passed"])
        self.assertEqual(res["tokens"]["qwen3-8-27b"]["input"], 55)
        self.assertEqual((res["turns"], res["capped"], res["error"]), (5, None, None))
        self.assertEqual((d / adapters.TRANSCRIPT).read_text(), (FIXTURES / "pass.jsonl").read_text())

    def test_the_tool_runs_in_the_work_folder_with_the_pi_home_made(self):
        self.fake_pi("pass.jsonl")
        self.run_cases()
        work, *_, pi_dir = self.seen.read_text().splitlines()
        argv = Path(f"{self.seen}.argv").read_text().splitlines()
        self.assertEqual(Path(work).name, "work")
        self.assertEqual(argv[argv.index("--model") + 1], MODEL)
        self.assertEqual(pi_dir, "pi-dir")

    def test_a_failed_run_saves_a_tool_error(self):
        self.fake_pi("retry-failed.jsonl")
        _, res = self.run_cases()
        self.assertFalse(res["passed"])
        self.assertEqual(res["error"], "tool")

    def test_the_key_reaches_only_the_tool_and_no_kept_file(self):
        self.fake_pi("pass.jsonl", 'echo "$GATEWAY_API_KEY" >leak.txt; echo "key $GATEWAY_API_KEY"\n'
                                   'echo "$GATEWAY_API_KEY" >"$HOME/.pi/agent/leak.txt"; echo "$GATEWAY_API_KEY" >&2')
        d, _ = self.run_cases()
        key, cursor_key, codex_key = self.seen.read_text().splitlines()[1:4]
        self.assertEqual(key, self.tokens["GATEWAY_API_KEY"])
        self.assertEqual((cursor_key, codex_key), ("", ""))
        self.assertTrue((d / "work" / "leak.txt").is_file())
        kept = [p for p in d.rglob("*") if p.is_file()] + [self.out]
        for path in kept:
            for token in self.tokens.values():
                self.assertNotIn(token.encode(), path.read_bytes(), str(path))

    def test_a_run_without_a_model_is_refused(self):
        self.fake_pi("pass.jsonl")
        with self.assertRaises(run.RunError) as caught:
            with open(os.devnull, "w") as out:
                run.run_cases("pi", "HEAD", [self.case], runs=1, out=out)
        self.assertIn("--model", str(caught.exception))
        self.assertFalse(self.seen.exists())
