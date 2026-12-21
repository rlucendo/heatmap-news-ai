"""The rules every workflow must follow (see CLAUDE.md and BRIEF.md)."""

import re
import subprocess
from pathlib import Path

import pytest
import yaml

from pipeline.validate import ROOT

WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def _load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # YAML 1.1 reads the key "on" as True.
    data["on"] = data.pop(True, data.get("on"))
    return data


def _steps(workflow: dict):
    for job_name, job in workflow["jobs"].items():
        for step in job.get("steps", []):
            yield job_name, step


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_third_party_actions_are_pinned_to_a_commit(path):
    for job_name, job in _load(path)["jobs"].items():
        uses = [step["uses"] for step in job.get("steps", []) if "uses" in step]
        if "uses" in job:
            uses.append(job["uses"])
        for action in uses:
            if action.startswith("./"):
                continue
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", action), (path.name, job_name, action)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda p: p.name)
def test_permissions_are_read_only_by_default(path):
    workflow = _load(path)
    assert workflow["permissions"] == {"contents": "read"}, path.name
    assert "pull_request_target" not in workflow["on"], path.name


def test_only_the_daily_build_step_gets_the_claude_key():
    for path in WORKFLOWS:
        text = path.read_text(encoding="utf-8")
        if path.name != "daily.yml":
            assert not re.search(r"secrets\.\w", text), path.name
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    users = [(job, step.get("name")) for job, step in _steps(daily) if re.search(r"secrets\.\w", str(step))]
    assert users == [("build", "Build the edition")]
    assert "contents" not in daily["jobs"]["build"].get("permissions", {})


def test_daily_runs_in_madrid_time_and_defaults_to_a_dry_run():
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    schedule = daily["on"]["schedule"]
    assert [entry["cron"] for entry in schedule] == ["43 7 * * *", "13 13 * * *", "13 20 * * *"]
    assert {entry["timezone"] for entry in schedule} == {"Europe/Madrid"}
    # Every run but the first adds to the edition, and they share a dollar a day.
    steps = {step["name"]: step for step in daily["jobs"]["build"]["steps"] if "name" in step}
    assert f"github.event.schedule != '{schedule[0]['cron']}'" in steps["Mode"]["env"]["UPDATE"]
    update, first = re.findall(r"'(\d\.\d+)'", steps["Build the edition"]["env"]["MAX_DAILY_USD"])
    assert float(first) + 2 * float(update) <= 1
    assert daily["on"]["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True
    # The job that can write runs no pipeline code.
    publish = daily["jobs"]["publish"]
    assert publish["permissions"] == {"contents": "write"}
    assert not any("python" in str(step.get("run", "")) for step in publish["steps"])


def test_commits_from_workflows_follow_the_commit_convention():
    for path in WORKFLOWS:
        for message in re.findall(r'git commit -m "([^"]+)"', path.read_text(encoding="utf-8")):
            assert re.match(r"^(feat|fix|docs|test|build|ci|refactor|chore)(\([a-z]+\))?: [a-z]", message)


def test_a_dry_run_or_a_rehearsal_never_publishes():
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    for job in ("publish", "deploy"):
        assert daily["jobs"][job]["if"] == "needs.build.outputs.publish == 'true'"
    steps = {step["name"]: step for step in daily["jobs"]["build"]["steps"] if "name" in step}
    mode = steps["Mode"]["run"]
    for dry_run, rehearsal, expected in [
        ("true", "false", "false"),
        ("false", "true", "false"),
        ("true", "true", "false"),
        ("false", "false", "true"),
    ]:
        env = {
            "DRY_RUN": dry_run,
            "REHEARSAL": rehearsal,
            "GITHUB_OUTPUT": "/dev/stdout",
            "PATH": "/usr/bin:/bin",
        }
        output = subprocess.run(["bash", "-c", mode], env=env, capture_output=True, text=True, check=True)
        assert output.stdout.split() == [f"dry_run={dry_run}", f"publish={expected}", "update=false"]
