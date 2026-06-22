#!/usr/bin/env python3
"""Load agents from YAML config and run them via the OpenAI Agents SDK."""

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import yaml
from agents import Agent, Runner, RunConfig, MultiProvider, HostedMCPTool


def resolve_env_vars(value):
    """Replace ${VAR} patterns with environment variable values."""
    if isinstance(value, str):
        return re.sub(
            r'\$\{(\w+)\}',
            lambda m: os.environ.get(m.group(1), m.group(0)),
            value,
        )
    if isinstance(value, dict):
        return {k: resolve_env_vars(v) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_env_vars(item) for item in value]
    return value


def build_tools(tool_defs):
    """Create tool objects from YAML definitions."""
    tools = []
    for t in tool_defs or []:
        if t["type"] == "hosted_mcp":
            tools.append(HostedMCPTool(tool_config={
                "type": "mcp",
                "server_label": t["server_label"],
                "server_url": t["server_url"],
                "require_approval": t.get("require_approval", "never"),
            }))
        else:
            print(f"Unknown tool type: {t['type']}", file=sys.stderr)
    return tools


def load_agents(config):
    """Build Agent objects from config, wiring up handoffs."""
    agent_map = {}

    # First pass: create agents without handoffs
    for defn in config["agents"]:
        agent_map[defn["name"]] = Agent(
            name=defn["name"],
            instructions=defn.get("instructions", ""),
            model=defn.get("model"),
            tools=build_tools(defn.get("tools")),
            handoffs=[],
        )

    # Second pass: wire handoffs by name
    for defn in config["agents"]:
        if "handoffs" in defn:
            agent = agent_map[defn["name"]]
            for ref in defn["handoffs"]:
                if ref not in agent_map:
                    print(f"Warning: handoff target '{ref}' not found", file=sys.stderr)
                    continue
                agent.handoffs.append(agent_map[ref])

    return agent_map


def find_entry_agent(config, agent_map):
    """Find the agent marked as entry point."""
    for defn in config["agents"]:
        if defn.get("entry"):
            return agent_map[defn["name"]]
    # Default to first agent
    first = config["agents"][0]["name"]
    print(f"No entry agent marked, using '{first}'")
    return agent_map[first]


async def main():
    parser = argparse.ArgumentParser(description="Run agents from YAML config")
    parser.add_argument("--config", default="agents.yaml", help="Path to agents YAML file")
    parser.add_argument("input", nargs="?", help="Override the input prompt from YAML")
    args = parser.parse_args()

    config_path = Path(args.config)
    if not config_path.exists():
        print(f"Config not found: {config_path}", file=sys.stderr)
        sys.exit(1)

    with open(config_path) as f:
        config = resolve_env_vars(yaml.safe_load(f))

    prompt = args.input or config.get("input")
    if not prompt:
        print("No input prompt provided (set in YAML or pass as argument)", file=sys.stderr)
        sys.exit(1)

    provider_cfg = config.get("provider", {})
    provider = MultiProvider(
        openai_base_url=provider_cfg.get("base_url"),
        openai_api_key=provider_cfg.get("api_key", "not-needed"),
        unknown_prefix_mode="model_id",
    )

    agent_map = load_agents(config)
    entry = find_entry_agent(config, agent_map)

    agents_summary = ", ".join(
        f"{d['name']}{'*' if d.get('entry') else ''}" for d in config["agents"]
    )
    print(f"Agents: {agents_summary}  (* = entry)")
    print(f"Input: {prompt}")
    print("-" * 60)

    result = await Runner.run(
        entry,
        prompt,
        run_config=RunConfig(model_provider=provider, tracing_disabled=True),
    )

    print()
    agent_chain = []
    for item in result.new_items:
        agent_name = item.agent.name

        if item.type == "handoff_call_item":
            target = item.raw_item.name.replace("transfer_to_", "").replace("_", " ").title()
            print(f"  {agent_name} -> handoff -> {target}")
            agent_chain.append(agent_name)

        elif item.type == "tool_call_item":
            tool_name = getattr(item.raw_item, "name", None) or type(item.raw_item).__name__
            args_str = getattr(item.raw_item, "arguments", None)
            if args_str:
                try:
                    params = json.loads(args_str)
                    params_fmt = ", ".join(f"{k}={v!r}" for k, v in params.items())
                except (json.JSONDecodeError, AttributeError):
                    params_fmt = args_str[:100]
            else:
                params_fmt = ""
            print(f"  {agent_name} -> tool: {tool_name}({params_fmt})")

        elif item.type == "message_output_item":
            if hasattr(item.raw_item, "content") and item.raw_item.content:
                texts = [c.text for c in item.raw_item.content if hasattr(c, "text")]
                if texts:
                    msg = " ".join(texts)
                    print(f"  {agent_name} -> response: {msg[:200]}")
                    if agent_name not in agent_chain:
                        agent_chain.append(agent_name)

    print()
    print("-" * 60)
    print(f"Chain: {' -> '.join(agent_chain)}")
    print(f"Final: {result.final_output}")


if __name__ == "__main__":
    asyncio.run(main())
