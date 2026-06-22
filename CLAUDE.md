# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What This Is

A YAML-driven agent runner that loads agent definitions from `agents.yaml`, builds them using the OpenAI Agents SDK, and runs them against any OpenAI-compatible LLM server. Currently used to monitor GitHub Actions CI jobs and file/update Jira bugs for failures.

## Running

```bash
# Set env vars for the LLM provider
export LLM_BASE_URL=http://localhost:8321
export LLM_API_KEY=your-token

# Run with default config
uv run --with openai-agents run.py

# Run with a different config or override the prompt
uv run --with openai-agents run.py --config path/to/agents.yaml
uv run --with openai-agents run.py "custom prompt here"
```

Dependencies: `openai-agents`, `pyyaml` (installed via `uv run --with`).

## Architecture

- **`run.py`** - Main entrypoint. Loads YAML config, resolves `${ENV_VAR}` substitutions, dynamically imports tool files, builds Agent objects with handoffs, and runs them via `Runner.run_streamed()`. Prints live streaming events (tool calls, handoffs, responses).

- **`agents.yaml`** - Declarative agent config: provider settings, input prompt, `max_turns`, and agent definitions with instructions, model, tools, and handoffs. Tools reference external Python files via `type: file` + `path`. Handoffs reference other agents by name.

- **`tools/`** - Python files containing `@function_tool` decorated functions. Loaded dynamically by `run.py` at startup. Each file is self-contained. These are designed to be mountable as ConfigMaps when containerized.
  - `gh_actions.py` - GitHub Actions API tools (list runs, get failed jobs, get step status/logs)
  - `bug_reporter.py` - Dummy Jira bug tools (search, file, comment) using local `bugs.json`. To be replaced with real Jira REST API calls.

## YAML Tool Types

- `type: file` + `path: tools/foo.py` - imports all `@function_tool` decorated functions from the file. Optional `functions: [name1, name2]` to cherry-pick.
- `type: hosted_mcp` - remote MCP server tool (server_label, server_url, require_approval).

## Key Design Decisions

- Tool files are loaded relative to the YAML file's directory, not cwd. This supports ConfigMap mounting where YAML and tools are in the same mount path.
- `bugs.json` is a dummy local store for testing the bug filing flow. The `BUGS_FILE` env var can override the path.
- Streaming output uses `Runner.run_streamed()` with `stream_events()` for live feedback.
