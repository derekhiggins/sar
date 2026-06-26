"""Bug reporting tools - Jira REST API implementation."""

import json
import os

import requests
from agents import function_tool

JIRA_URL = os.environ.get("JIRA_URL", "https://redhat.atlassian.net")
JIRA_EMAIL = os.environ.get("JIRA_EMAIL", "")
JIRA_API_TOKEN = os.environ.get("JIRA_API_TOKEN", "")
JIRA_PROJECT = os.environ.get("JIRA_PROJECT", "RHOAIENG")
JIRA_COMPONENT = os.environ.get("JIRA_COMPONENT", "OGX Core")
JIRA_TEAM_ID = os.environ.get("JIRA_TEAM_ID", "ec74d716-af36-4b3c-950f-f79213d08f71-71")
DRY_RUN = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")


def _jira_request(method, path, payload=None):
    if not JIRA_EMAIL or not JIRA_API_TOKEN:
        return None, "JIRA_EMAIL and JIRA_API_TOKEN env vars must be set"
    url = f"{JIRA_URL}/rest/api/3{path}"
    resp = requests.request(
        method, url,
        auth=(JIRA_EMAIL, JIRA_API_TOKEN),
        headers={"Content-Type": "application/json"},
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        try:
            detail = resp.json()
            msgs = detail.get("errorMessages", []) + list(detail.get("errors", {}).values())
            return None, f"Jira API error {resp.status_code}: {'; '.join(msgs)}"
        except Exception:
            return None, f"Jira API error {resp.status_code}: {resp.text[:500]}"
    if resp.status_code == 204 or not resp.text:
        return {}, None
    return resp.json(), None


def _text_to_adf(text):
    paragraphs = []
    for line in text.split("\n"):
        if line.strip():
            paragraphs.append({
                "type": "paragraph",
                "content": [{"type": "text", "text": line}],
            })
        else:
            paragraphs.append({"type": "paragraph", "content": []})
    return {"type": "doc", "version": 1, "content": paragraphs}


def _adf_with_link(text, url, link_label):
    """Build ADF doc with text paragraphs followed by a link paragraph."""
    doc = _text_to_adf(text)
    doc["content"].append({
        "type": "paragraph",
        "content": [
            {"type": "text", "text": f"{link_label}: "},
            {
                "type": "text",
                "text": url,
                "marks": [{"type": "link", "attrs": {"href": url}}],
            },
        ],
    })
    return doc


def _render_adf_text(adf):
    """Extract plain text from an ADF document."""
    if not adf or not isinstance(adf, dict):
        return ""
    lines = []
    for block in adf.get("content", []):
        parts = []
        for node in block.get("content", []):
            if node.get("type") == "text":
                parts.append(node.get("text", ""))
        lines.append("".join(parts))
    return "\n".join(lines)


@function_tool
def search_open_bugs(repo: str, workflow_name: str) -> str:
    """Search for existing open bugs matching a repo and workflow name.
    Returns the full bug including description, comments, and run_url
    so you can check whether new information exists before commenting."""
    jql = (
        f'project = {JIRA_PROJECT} AND component = "{JIRA_COMPONENT}" '
        f'AND summary ~ "CI: {workflow_name}" '
        f'AND status NOT IN (Resolved, Closed)'
    )
    data, err = _jira_request("POST", "/search/jql", {
        "jql": jql,
        "maxResults": 5,
        "fields": ["summary", "status", "description", "comment", "labels", "created", "updated"],
    })
    if err:
        return f"Search failed: {err}"

    issues = data.get("issues", [])
    if not issues:
        return "No matching open bugs found."

    issue = issues[0]
    fields = issue["fields"]
    comments = []
    comment_data = fields.get("comment", {})
    for c in comment_data.get("comments", []):
        comments.append({
            "author": c.get("author", {}).get("displayName", "unknown"),
            "created": c.get("created", ""),
            "text": _render_adf_text(c.get("body")),
        })

    result = {
        "id": issue["key"],
        "summary": fields.get("summary", ""),
        "status": fields.get("status", {}).get("name", ""),
        "description": _render_adf_text(fields.get("description")),
        "comments": comments,
        "created": fields.get("created", ""),
        "updated": fields.get("updated", ""),
        "url": f"{JIRA_URL}/browse/{issue['key']}",
    }
    return json.dumps(result, indent=2)


@function_tool
def file_bug(repo: str, summary: str, description: str, workflow_name: str, run_url: str) -> str:
    """File a new bug for a CI failure. Fields:
    - repo: GitHub repo (e.g. opendatahub-io/ogx-distribution)
    - summary: Short bug title
    - description: Detailed description of the failure
    - workflow_name: Name of the failing workflow
    - run_url: Link to the failed run"""
    if DRY_RUN:
        return f"[DRY RUN] Would file bug: {summary} (workflow: {workflow_name}, run: {run_url})"

    adf_desc = _adf_with_link(description, run_url, "Failed run")
    payload = {
        "fields": {
            "project": {"key": JIRA_PROJECT},
            "issuetype": {"name": "Bug"},
            "summary": summary,
            "description": adf_desc,
            "components": [{"name": JIRA_COMPONENT}],
            "labels": [f"repo:{repo.replace('/', '_')}", f"workflow:{workflow_name.replace(' ', '_')}"],
            "customfield_10001": JIRA_TEAM_ID,
        },
    }
    data, err = _jira_request("POST", "/issue", payload)
    if err:
        return f"Failed to file bug: {err}"

    key = data.get("key", "unknown")
    return f"Bug filed: {key} - {summary} ({JIRA_URL}/browse/{key})"


@function_tool
def add_bug_comment(bug_id: str, comment: str) -> str:
    """Add a comment to an existing bug with updated failure info."""
    if DRY_RUN:
        return f"[DRY RUN] Would add comment to {bug_id}: {comment[:200]}"

    adf_body = _text_to_adf(comment)
    data, err = _jira_request("POST", f"/issue/{bug_id}/comment", {"body": adf_body})
    if err:
        return f"Failed to add comment: {err}"
    return f"Comment added to {bug_id}"
