"""GitHub Actions tools for CI monitoring."""

import json
import re
import subprocess
from agents import function_tool


@function_tool
def gh_list_workflow_runs(repo: str, event: str = "schedule", per_page: int = 30) -> str:
    """List recent GitHub Actions workflow runs, returning only the most recent
    run per workflow name. Workflows whose latest run succeeded are excluded."""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs?event={event}&per_page={per_page}",
         "--jq", '.workflow_runs[] | {id, name, status, conclusion, created_at, html_url}'],
        capture_output=True, text=True, timeout=30,
    )
    if result.returncode != 0:
        return result.stderr or "API request failed"

    # Keep only the most recent decisive run per workflow (runs are returned newest-first).
    # Skip in-progress and cancelled runs so they don't mask a previous failure.
    seen = {}
    for line in result.stdout.strip().splitlines():
        try:
            run = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = run.get("name", "")
        if name not in seen and run.get("conclusion") in ("success", "failure"):
            seen[name] = run

    failed = [r for r in seen.values() if r.get("conclusion") == "failure"]
    if not failed:
        return "No currently-failing scheduled workflows found."
    return "\n".join(json.dumps(r) for r in failed)


@function_tool
def gh_get_failed_jobs(repo: str, run_id: str) -> str:
    """Get failed job details for a specific workflow run."""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/runs/{run_id}/jobs",
         "--jq", '.jobs[] | select(.conclusion == "failure") | {name, conclusion, started_at, completed_at, html_url}'],
        capture_output=True, text=True, timeout=30,
    )
    return result.stdout or result.stderr


@function_tool
def gh_get_job_steps(repo: str, job_id: str) -> str:
    """List all steps for a job with their pass/fail status and step number."""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/jobs/{job_id}",
         "--jq", '.steps[] | {number, name, status, conclusion}'],
        capture_output=True, text=True, timeout=30,
    )
    return result.stdout or result.stderr


@function_tool
def gh_get_step_log(repo: str, job_id: str, step_number: int, max_chars: int = 5000) -> str:
    """Get the log output for a job. Returns the tail of the log with repeated
    lines collapsed. The step_number is accepted but the full job log tail is
    returned since step-level parsing is unreliable."""
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/actions/jobs/{job_id}/logs",
         "--method", "GET"],
        capture_output=True, text=True, timeout=60,
    )
    log = result.stdout or result.stderr
    # gh follows a 302 to Azure Blob Storage. If the pod can't reach Azure,
    # the error looks like: Get "https://productionresultssa...": dial tcp ...
    if log.startswith("Get "):
        return f"Log download failed (cannot reach Azure Blob Storage from this environment): {log[:200]}"
    if not log:
        return "No log output available."

    lines = log.splitlines()
    strip_ts = lambda s: re.sub(r'^\d{4}-\d{2}-\d{2}T[\d:.]+Z\s*', '', s)

    # Strip timestamps and collapse repeated lines
    cleaned = []
    prev = None
    repeat_count = 0
    for line in lines:
        line = strip_ts(line)
        if line == prev:
            repeat_count += 1
            continue
        if repeat_count > 0:
            cleaned.append(f"  ... repeated {repeat_count} more times")
            repeat_count = 0
        prev = line
        cleaned.append(line)
    if repeat_count > 0:
        cleaned.append(f"  ... repeated {repeat_count} more times")

    text = "\n".join(cleaned)
    if len(text) > max_chars:
        text = f"... (truncated)\n{text[-max_chars:]}"
    return text
