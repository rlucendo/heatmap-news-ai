"""The rules every workflow must follow (see CLAUDE.md and BRIEF.md)."""

import re
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

from pipeline.schedule import Schedule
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
    assert "write" not in daily["jobs"]["build"]["permissions"].values()


def test_daily_runs_in_madrid_time_and_defaults_to_a_dry_run():
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    [schedule] = daily["on"]["schedule"]
    assert schedule["timezone"] == "Europe/Madrid"
    # There is a run at every time of the day that config/pipeline.yaml plans.
    minutes, hours = schedule["cron"].split()[:2]
    first, last = map(int, hours.split("-"))
    for slot in Schedule.load().slots:
        assert str(slot.minute) in minutes.split(",") and first <= slot.hour <= last
    # The three runs of a day that do something share a dollar.
    build = daily["jobs"]["build"]
    steps = {step["name"]: step for step in build["steps"] if "name" in step}
    update, first_run = re.findall(r"'(\d\.\d+)'", steps["Build the edition"]["env"]["MAX_DAILY_USD"])
    assert float(first_run) + 2 * float(update) <= 1
    # A run that waited in the queue must see the edition that the one before published.
    assert build["steps"][0]["with"]["ref"] == "${{ github.ref }}"
    assert build["permissions"] == {"contents": "read", "actions": "read"}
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
    assert steps["Build the edition"]["if"] == "steps.mode.outputs.action != 'none'"
    for dry_run, rehearsal, expected in [
        ("true", "false", "false"),
        ("false", "true", "false"),
        ("true", "true", "false"),
        ("false", "false", "true"),
    ]:
        output = _mode(steps["Mode"]["run"], DRY_RUN=dry_run, REHEARSAL=rehearsal)
        assert output == {"dry_run": dry_run, "publish": expected, "action": "build"}


def _mode(script: str, path: str = "/usr/bin:/bin", **env) -> dict[str, str]:
    """Run the Mode step and return what it writes to $GITHUB_OUTPUT."""
    with tempfile.NamedTemporaryFile("r", encoding="utf-8") as output:
        defaults = {"DRY_RUN": "false", "REHEARSAL": "false", "UPDATE": "false", "SCHEDULED": "false"}
        environment = {**defaults, **env, "GITHUB_OUTPUT": output.name, "PATH": path}
        subprocess.run(["bash", "-e", "-c", script], env=environment, capture_output=True, check=True)
        return dict(line.split("=", 1) for line in output.read().splitlines())


def test_a_scheduled_run_does_only_what_is_due(tmp_path):
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    script = next(s["run"] for s in daily["jobs"]["build"]["steps"] if s.get("name") == "Mode")
    (tmp_path / "gh").write_text("#!/bin/sh\necho 2026-12-22T12:13:00Z\necho 2026-12-22T12:43:00Z\n")
    python = tmp_path / "python"
    path = f"{tmp_path}:/usr/bin:/bin"
    (tmp_path / "gh").chmod(0o755)

    def scheduled(answer: str) -> dict[str, str]:
        # It answers only if it gets the times of the failed runs from GitHub.
        python.write_text(f'#!/bin/sh\n[ "$(echo "$5" | wc -l)" = 2 ] && echo "{answer}"\n')
        python.chmod(0o755)
        return _mode(script, path, SCHEDULED="true", GITHUB_REPOSITORY="owner/repo")

    assert scheduled("action=build") == {"dry_run": "false", "publish": "true", "action": "build"}
    assert scheduled("action=update") == {"dry_run": "false", "publish": "true", "action": "update"}
    assert scheduled("action=none") == {"dry_run": "false", "publish": "false", "action": "none"}
    # Without a clear answer the run stops: it must never end in a paid edition.
    for strange in ("", "action=", "action=maybe"):
        with pytest.raises(subprocess.CalledProcessError):
            scheduled(strange)
