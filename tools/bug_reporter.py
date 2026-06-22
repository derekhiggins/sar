"""Bug reporting tools - dummy implementation for testing."""

import json
import os
from datetime import datetime
from pathlib import Path

from agents import function_tool

BUGS_FILE = Path(os.environ.get("BUGS_FILE", "bugs.json"))


def _load_bugs():
    if BUGS_FILE.exists():
        return json.loads(BUGS_FILE.read_text())
    return []


def _save_bugs(bugs):
    BUGS_FILE.write_text(json.dumps(bugs, indent=2))


@function_tool
def search_open_bugs(repo: str, workflow_name: str) -> str:
    """Search for existing open bugs matching a repo and workflow name.
    Returns the full bug including description, comments, and run_url
    so you can check whether new information exists before commenting."""
    bugs = _load_bugs()
    matches = [
        b for b in bugs
        if b["status"] == "open"
        and b["repo"] == repo
        and b.get("workflow_name", "").lower() == workflow_name.lower()
    ]
    if not matches:
        return "No matching open bugs found."
    return json.dumps(matches[0], indent=2)


@function_tool
def file_bug(repo: str, summary: str, description: str, workflow_name: str, run_url: str) -> str:
    """File a new bug for a CI failure. Fields:
    - repo: GitHub repo (e.g. opendatahub-io/ogx-distribution)
    - summary: Short bug title
    - description: Detailed description of the failure
    - workflow_name: Name of the failing workflow
    - run_url: Link to the failed run"""
    bugs = _load_bugs()
    bug_id = f"RHOAIENG-{10000 + len(bugs)}"
    bug = {
        "id": bug_id,
        "project": "RHOAIENG",
        "component": "OGX Core",
        "type": "Bug",
        "status": "open",
        "repo": repo,
        "summary": summary,
        "description": description,
        "workflow_name": workflow_name,
        "run_url": run_url,
        "created": datetime.now().isoformat(),
        "comments": [],
    }
    bugs.append(bug)
    _save_bugs(bugs)
    return f"Bug filed: {bug_id} - {summary}"


@function_tool
def add_bug_comment(bug_id: str, comment: str) -> str:
    """Add a comment to an existing bug with updated failure info."""
    bugs = _load_bugs()
    for b in bugs:
        if b["id"] == bug_id:
            b["comments"].append({
                "text": comment,
                "created": datetime.now().isoformat(),
            })
            _save_bugs(bugs)
            return f"Comment added to {bug_id}"
    return f"Bug {bug_id} not found"
