"""The rules every workflow must follow (see CLAUDE.md and BRIEF.md)."""

import re
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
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


def test_each_key_goes_to_a_single_step():
    allowed = {
        ("daily.yml", "build", "Build the edition"): {"ANTHROPIC_API_KEY"},
        ("telegram.yml", "send", "Send the post"): {"TELEGRAM_BOT_TOKEN"},
    }
    found, mentions = {}, 0
    for path in WORKFLOWS:
        # Also the ones that aren't in a step, such as `secrets: inherit`.
        mentions += len(re.findall(r"\bsecrets\b'?\s*[.:\[]", str(_load(path))))
        for job, step in _steps(_load(path)):
            keys = set(re.findall(r"secrets\.(\w+)", str(step)))
            if keys:
                found[path.name, job, step.get("name")] = keys
    assert found == allowed and mentions == len(allowed)
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    assert "write" not in daily["jobs"]["build"]["permissions"].values()


def test_the_job_with_the_key_of_the_bot_only_sends():
    telegram = _load(ROOT / ".github" / "workflows" / "telegram.yml")
    send = telegram["jobs"]["send"]
    # The environment only gives its key to runs of main.
    assert send["environment"] == "telegram" and "permissions" not in send
    commands = [step["run"] for step in send["steps"] if "run" in step]
    assert commands == ["python3 -m pipeline.telegram out/post"]
    assert not any("setup-python" in step.get("uses", "") for step in send["steps"])


def test_a_post_by_hand_goes_to_the_test_channel():
    telegram = _load(ROOT / ".github" / "workflows" / "telegram.yml")
    assert set(telegram["on"]) == {"workflow_dispatch"}
    channel = telegram["on"]["workflow_dispatch"]["inputs"]["channel"]
    assert channel["default"] == "Test channel" and channel["options"] == ["Test channel", "Public channel"]
    [step] = [step for step in telegram["jobs"]["send"]["steps"] if step.get("name") == "Send the post"]
    # Without the public one it falls back to the test one, never the other way round.
    assert step["env"]["TELEGRAM_CHAT"] == (
        "${{ inputs.channel == 'Public channel' && vars.TELEGRAM_CHANNEL || vars.TELEGRAM_TEST_CHANNEL }}"
    )


def test_the_post_of_the_day_is_asked_for_once(tmp_path):
    announce = _load(ROOT / ".github" / "workflows" / "daily.yml")["jobs"]["announce"]
    # After the deploy, so its links work; and never in updates, repeated runs or other requests.
    assert announce["needs"] == ["build", "deploy"]
    for condition in (
        "vars.TELEGRAM_ENABLED == 'true'",
        "github.ref == 'refs/heads/main'",
        "github.run_attempt == 1",
        "inputs.what == 'What is due now'",
        "needs.build.outputs.built == 'true'",
    ):
        assert condition in announce["if"]
    assert "||" not in announce["if"] and "always" not in announce["if"]
    assert announce["permissions"] == {"actions": "write"}
    [step] = announce["steps"]
    log, gh = tmp_path / "log", tmp_path / "gh"

    def asked(before: int) -> str:
        log.write_text("")
        gh.write_text(f'#!/bin/sh\necho "$*" >> {log}\ncase "$*" in *per_page*) echo {before};; esac\n')
        gh.chmod(0o755)
        env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "GITHUB_REPOSITORY": "o/r", "EDITION": "2026-12-23"}
        subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, check=True)
        return log.read_text()

    first = asked(before=0)
    assert "inputs[channel]=Public channel -f inputs[edition]=2026-12-23" in first
    # It looks for the name that telegram.yml gives to its runs.
    assert 'display_title == "Public channel · 2026-12-23"' in first
    telegram = _load(ROOT / ".github" / "workflows" / "telegram.yml")
    assert telegram["run-name"].startswith("${{ inputs.channel }} · ${{ inputs.edition")
    assert "dispatches" not in asked(before=1)


def test_daily_does_what_is_due_unless_told_otherwise():
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    # Only the clock starts it, or a person.
    assert set(daily["on"]) == {"workflow_dispatch"}
    what = daily["on"]["workflow_dispatch"]["inputs"]["what"]
    assert what["default"] == what["options"][0] == "What is due now"
    # The three runs of a day that do something share a dollar.
    build = daily["jobs"]["build"]
    steps = {step["name"]: step for step in build["steps"] if "name" in step}
    update, first_run = re.findall(r"'(\d\.\d+)'", steps["Build the edition"]["env"]["MAX_DAILY_USD"])
    assert float(first_run) + 2 * float(update) <= 1
    # A run that waited in the queue must see the edition that the one before published.
    assert build["steps"][0]["with"]["ref"] == "${{ github.ref }}"
    assert build["permissions"] == {"contents": "read", "actions": "read"}
    # The job that can write runs no pipeline code.
    publish = daily["jobs"]["publish"]
    assert publish["permissions"] == {"contents": "write"}
    assert not any("python" in str(step.get("run", "")) for step in publish["steps"])


def test_the_site_is_published_even_without_the_image_of_shared_links():
    pages = _load(ROOT / ".github" / "workflows" / "pages.yml")
    [step] = [step for _, step in _steps(pages) if "share_image" in str(step.get("run"))]
    assert step["continue-on-error"] is True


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
    expected = {
        "Add the latest news": {"dry_run": "false", "publish": "true", "action": "update"},
        "Build it again": {"dry_run": "false", "publish": "true", "action": "build"},
        "Rehearsal (not published)": {"dry_run": "false", "publish": "false", "action": "build"},
        "Dry run (test data)": {"dry_run": "true", "publish": "false", "action": "build"},
    }
    options = daily["on"]["workflow_dispatch"]["inputs"]["what"]["options"]
    assert options[1:] == list(expected)
    for what, output in expected.items():
        assert _mode(steps["Mode"]["run"], WHAT=what) == output
    with pytest.raises(subprocess.CalledProcessError):
        _mode(steps["Mode"]["run"], WHAT="something else")


def _mode(script: str, path: str = "/usr/bin:/bin", **env) -> dict[str, str]:
    """Run the Mode step and return what it writes to $GITHUB_OUTPUT."""
    with tempfile.NamedTemporaryFile("r", encoding="utf-8") as output:
        environment = {**env, "GITHUB_OUTPUT": output.name, "PATH": path}
        subprocess.run(["bash", "-e", "-c", script], env=environment, capture_output=True, check=True)
        return dict(line.split("=", 1) for line in output.read().splitlines())


def test_a_run_of_the_clock_does_only_what_is_due(tmp_path):
    daily = _load(ROOT / ".github" / "workflows" / "daily.yml")
    script = next(s["run"] for s in daily["jobs"]["build"]["steps"] if s.get("name") == "Mode")
    (tmp_path / "gh").write_text("#!/bin/sh\necho 2026-12-22T12:13:00Z\necho 2026-12-22T12:43:00Z\n")
    python = tmp_path / "python"
    path = f"{tmp_path}:/usr/bin:/bin"
    (tmp_path / "gh").chmod(0o755)

    def due(answer: str) -> dict[str, str]:
        # It answers only if it gets the times of the failed runs from GitHub.
        python.write_text(f'#!/bin/sh\n[ "$(echo "$5" | wc -l)" = 2 ] && echo "{answer}"\n')
        python.chmod(0o755)
        return _mode(script, path, WHAT="What is due now", GITHUB_REPOSITORY="owner/repo")

    assert due("action=build") == {"dry_run": "false", "publish": "true", "action": "build"}
    assert due("action=update") == {"dry_run": "false", "publish": "true", "action": "update"}
    assert due("action=none") == {"dry_run": "false", "publish": "false", "action": "none"}
    # Without a clear answer the run stops: it must never end in a paid edition.
    for strange in ("", "action=", "action=maybe"):
        with pytest.raises(subprocess.CalledProcessError):
            due(strange)


def test_the_owner_hears_of_every_failure():
    # GitHub only tells whoever started the run, and these are started by the clock.
    for name in ("daily.yml", "clock.yml", "telegram.yml"):
        jobs = _load(ROOT / ".github" / "workflows" / name)["jobs"]
        alert = jobs.pop("alert")
        assert alert["uses"] == "./.github/workflows/alert.yml"
        needs = alert["needs"] if isinstance(alert["needs"], list) else [alert["needs"]]
        assert set(needs) == set(jobs), name
        assert "'failure'" in alert["if"] and "'cancelled'" in alert["if"]


def test_a_failure_opens_one_issue_and_the_next_ones_are_added_to_it(tmp_path):
    [(_, step)] = _steps(_load(ROOT / ".github" / "workflows" / "alert.yml"))
    log = tmp_path / "log"
    gh = tmp_path / "gh"

    def alert(open_issue: str) -> str:
        log.write_text("")
        gh.write_text(
            f'#!/bin/sh\necho "$*" >> {log}\ncase "$*" in *state=open*) echo "{open_issue}";; esac\n'
        )
        gh.chmod(0o755)
        env = {
            "PATH": f"{tmp_path}:/usr/bin:/bin",
            "GITHUB_REPOSITORY": "owner/repo",
            "OWNER": "owner",
            "WHAT": "Daily edition",
            "RUN_URL": "https://github.com/owner/repo/actions/runs/1",
        }
        subprocess.run(["bash", "-e", "-c", step["run"]], env=env, capture_output=True, check=True)
        return log.read_text().splitlines()[-1]

    first = alert(open_issue="")
    assert first.startswith("api -X POST repos/owner/repo/issues -f title=Daily edition failed")
    assert "assignees[]=owner" in first and "actions/runs/1" in first
    assert alert(open_issue="7").startswith("api -X POST repos/owner/repo/issues/7/comments")


def test_the_clock_never_runs_without_waiting(tmp_path):
    clock = _load(ROOT / ".github" / "workflows" / "clock.yml")
    assert clock["concurrency"] == {"group": "clock", "cancel-in-progress": False}
    # If the chain breaks, the schedule starts it again after every time of the day we plan.
    [schedule] = clock["on"]["schedule"]
    assert schedule["timezone"] == "Europe/Madrid"
    first, last = map(int, schedule["cron"].split()[1].split("-"))
    assert all(first <= slot.hour < last for slot in Schedule.load().slots)
    assert set(clock["jobs"]) == {"tick", "alert"}
    job = clock["jobs"]["tick"]
    assert job["environment"] == "clock" and job["if"] == "github.ref == 'refs/heads/main'"
    # It can start runs, so it runs nothing but these two steps.
    assert job["permissions"] == {"actions": "write"}
    ask, wait = job["steps"]
    assert "daily.yml/dispatches" in ask["run"]

    def starts_again(minutes: int, others: int) -> bool:
        created = (datetime.now(UTC) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        log = tmp_path / "log"
        log.write_text("")
        gh = tmp_path / "gh"
        gh.write_text(
            f'#!/bin/sh\necho "$*" >> {log}\n'
            f'case "$*" in *actions/runs/1*) echo {created};; *per_page*) echo {others};; esac\n'
        )
        gh.chmod(0o755)
        env = {"PATH": f"{tmp_path}:/usr/bin:/bin", "GITHUB_REPOSITORY": "owner/repo", "GITHUB_RUN_ID": "1"}
        subprocess.run(["bash", "-e", "-c", wait["run"]], env=env, capture_output=True, check=True)
        return "clock.yml/dispatches" in log.read_text()

    assert starts_again(minutes=20, others=0)
    # Without the timer of the environment it would never stop.
    assert not starts_again(minutes=0, others=0)
    # There is never more than one chain.
    assert not starts_again(minutes=20, others=1)


REQUIREMENTS = ROOT / "requirements"
WANTED = re.compile(r"^([A-Za-z0-9._-]+)==(\S+)", re.MULTILINE)


def _versions(path: Path) -> dict[str, str]:
    found = WANTED.findall(path.read_text(encoding="utf-8"))
    return {re.sub(r"[-_.]+", "-", name).lower(): version for name, version in found}


def test_workflows_install_only_locked_libraries():
    commands = [
        line.strip()
        for path in (*WORKFLOWS, ROOT / "Makefile")
        for line in path.read_text(encoding="utf-8").splitlines()
        if "pip install" in line
    ]
    assert len(commands) == 6
    for command in commands:
        assert re.search(r"pip install --require-hashes -r requirements/\w+\.txt$", command), command


@pytest.mark.parametrize("name", ["run", "preview", "dev"])
def test_the_locked_versions_are_the_ones_that_the_project_asks_for(name):
    asked = _versions(REQUIREMENTS / f"{name}.in")
    text = (REQUIREMENTS / f"{name}.txt").read_text(encoding="utf-8")
    locked = _versions(REQUIREMENTS / f"{name}.txt")
    assert asked and asked.items() <= locked.items(), "run `make lock`"
    # Every library has its fingerprint, and the three files agree.
    entries = re.split(r"\n(?=[A-Za-z0-9])", text)[1:]
    assert len(entries) == len(locked) and all("--hash=sha256:" in entry for entry in entries)
    assert _versions(REQUIREMENTS / "run.txt").items() <= locked.items()


def test_dependabot_follows_the_commit_convention():
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    updates = {update["package-ecosystem"]: update for update in config["updates"]}
    assert set(updates) == {"pip", "github-actions"}
    assert updates["pip"]["directory"] == "/requirements"
    assert {u["commit-message"]["prefix"] for u in updates.values()} == {"build", "ci"}
    # Without update-types it would ignore the security fixes too.
    assert all(rule["update-types"] for rule in updates["pip"]["ignore"])
