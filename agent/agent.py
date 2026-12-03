import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import anthropic

MODEL = "claude-sonnet-5-5"
MAX_TURNS = 20
TIME_BUDGET_SECONDS = 90
BUNDLED_PROJECT = Path(__file__).resolve().parent.parent / "project"

SYSTEM_PROMPT = (
    "You are a careful coding agent. You fix small bugs in a Python project. "
    "Use list_files and read_file to look at the code, run_tests to see what fails, "
    "and write_file to change files. Keep changes minimal and do not edit the tests "
    "unless the task asks for it. Run the tests again after every change. When the "
    "tests pass, or you cannot make progress, reply with a short summary of what you "
    "changed and the final test result."
)

TOOLS = [
    {
        "name": "list_files",
        "description": "List every file in the working directory, as paths relative to it.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "read_file",
        "description": "Read a text file from the working directory.",
        "input_schema": {
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path relative to the working directory."}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "write_file",
        "description": "Create or overwrite a text file in the working directory with the full new content.",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path relative to the working directory."},
                "content": {"type": "string", "description": "The complete new file content."},
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_tests",
        "description": "Run pytest in the working directory and return the exit code and output.",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]


class Workspace:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _resolve(self, path: str) -> Path:
        target = (self.root / path).resolve()
        if target != self.root and self.root not in target.parents:
            raise ValueError(f"path {path!r} is outside the working directory")
        return target

    def list_files(self) -> str:
        files = sorted(
            str(p.relative_to(self.root))
            for p in self.root.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts
        )
        return "\n".join(files) or "(no files)"

    def read_file(self, path: str) -> str:
        target = self._resolve(path)
        if not target.is_file():
            raise FileNotFoundError(f"no file at {path!r}")
        return target.read_text(encoding="utf-8")

    def write_file(self, path: str, content: str) -> str:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} characters to {path}"

    def run_tests(self) -> str:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=self.root,
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = (result.stdout + result.stderr)[-6000:]
        return f"exit code {result.returncode}\n{output}"

    def call(self, name: str, arguments: dict) -> str:
        if name == "list_files":
            return self.list_files()
        if name == "read_file":
            return self.read_file(arguments["path"])
        if name == "write_file":
            return self.write_file(arguments["path"], arguments["content"])
        if name == "run_tests":
            return self.run_tests()
        raise ValueError(f"unknown tool {name!r}")


def prepare_workdir(workdir: str | None) -> Path:
    if workdir:
        path = Path(workdir)
        path.mkdir(parents=True, exist_ok=True)
        return path
    path = Path(tempfile.mkdtemp(prefix="harbor-coding-")) / "project"
    shutil.copytree(BUNDLED_PROJECT, path)
    return path


def run(task: str, workdir: str | None = None) -> dict:
    workspace = Workspace(prepare_workdir(workdir))
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": task}]
    tool_calls = []
    final_text = ""
    stop_reason = None
    started = time.monotonic()

    for _ in range(MAX_TURNS):
        if time.monotonic() - started > TIME_BUDGET_SECONDS:
            stop_reason = "time_budget"
            break
        response = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )
        stop_reason = response.stop_reason
        messages.append({"role": "assistant", "content": response.content})
        text = "".join(block.text for block in response.content if block.type == "text")
        if text:
            final_text = text

        if stop_reason == "pause_turn":
            continue
        if stop_reason != "tool_use":
            break

        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            try:
                output = workspace.call(block.name, dict(block.input))
                is_error = False
            except Exception as exc:
                output = f"error: {exc}"
                is_error = True
            tool_calls.append({"id": block.id, "name": block.name, "arguments": dict(block.input), "is_error": is_error})
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": output, "is_error": is_error})
        messages.append({"role": "user", "content": results})

    tests = workspace.run_tests()
    return {
        "content": final_text,
        "stop_reason": stop_reason,
        "workdir": str(workspace.root),
        "tests_passed": tests.startswith("exit code 0"),
        "tests_output": tests,
        "tool_calls": tool_calls,
    }


def task_from_input(raw: str) -> str:
    raw = raw.strip()
    try:
        payload = json.loads(raw)
    except ValueError:
        return raw
    if not isinstance(payload, dict):
        return raw
    new_message = payload.get("new_message")
    if isinstance(new_message, dict) and new_message.get("content"):
        return str(new_message["content"])
    if isinstance(new_message, str) and new_message:
        return new_message
    for message in reversed(payload.get("messages") or []):
        if isinstance(message, dict) and message.get("role") == "user" and message.get("content"):
            return str(message["content"])
    return str(payload.get("task") or "")


def summary(result: dict) -> str:
    status = "pass" if result["tests_passed"] else "fail"
    return f"{result['content'].strip()}\n\nTests: {status}."


def main() -> None:
    parser = argparse.ArgumentParser(description="Fix small bugs in a Python project with Claude.")
    parser.add_argument("task", nargs="?", help="What to fix, in plain words. Read from stdin when left out.")
    parser.add_argument("--workdir", help="Project folder to work in. Defaults to a fresh copy of the bundled project.")
    parser.add_argument("--json", action="store_true", help="Print the full result as JSON.")
    args = parser.parse_args()
    task = args.task if args.task else task_from_input(sys.stdin.read())
    if not task:
        parser.error("give a task as an argument or on stdin")
    result = run(task, args.workdir)
    print(json.dumps(result, indent=2) if args.json else summary(result))


if __name__ == "__main__":
    main()
