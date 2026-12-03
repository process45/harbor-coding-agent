# Harbor coding agent (Anthropic only)

A small coding agent for simulation tests. Given a task in plain words, it fixes small bugs
in a tiny bundled Python project (`project/`, a hotel inventory module with pytest tests)
using Claude (`claude-sonnet-5-5`) through the Anthropic Python SDK. It reads one secret,
`ANTHROPIC_API_KEY`, and calls no other provider.

## Entry point

`agent/agent.py`:

- `run(task: str, workdir: str | None = None) -> dict` runs the agent loop and returns
  `{"content", "stop_reason", "workdir", "tests_passed", "tests_output", "tool_calls"}`.
- CLI: `python agent/agent.py "fix the failing tests"` prints Claude's summary and the final
  test result; `--json` prints the full result instead.
- With no task argument, the CLI reads the task from stdin: plain text, or the FutureAGI turn
  envelope as JSON (`new_message.content`, else the last user message in `messages`).
  One run is capped at 20 model turns and about 90 seconds.

With no `--workdir`, each run works on a fresh copy of `project/` in a temporary folder,
so the bundled project keeps its bugs. Pass `--workdir <folder>` to work on another project.

## Tools

| Tool          | Arguments         | Behaviour                                               |
|---------------|-------------------|---------------------------------------------------------|
| `list_files`  | none              | Every file in the working directory.                    |
| `read_file`   | `path`            | Text of one file.                                        |
| `write_file`  | `path`, `content` | Overwrites one file with the full new content.          |
| `run_tests`   | none              | Runs pytest in the working directory, returns the output. |

Paths are relative to the working directory; anything outside it is refused.

## Bundled project

`project/inventory.py` has three seeded bugs that make three of the six tests in
`project/tests/test_inventory.py` fail: `total_quantity` skips the first item,
`average_price` divides by the wrong count, and `low_stock` uses the wrong comparison.

## Configuration

| Variable            | Purpose                           |
|---------------------|-----------------------------------|
| `ANTHROPIC_API_KEY` | Required. The Anthropic API key.  |

## Running it

```
pip install -r requirements.txt
ANTHROPIC_API_KEY=... python agent/agent.py "Make the failing tests in the inventory project pass."
```
