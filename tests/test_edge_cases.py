"""Commands from public bug reports, and harmless look-alikes that must stay quiet."""

import json
from pathlib import Path

import pytest

from agentguard.safety import inspect_command

CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "benchmarks/cases.json").read_text(encoding="utf-8")
)["cases"]


# Agents delete merged branches all day and git prints the hash to get one back,
# so this is left alone on purpose. It counts as a miss in the published score.
LET_THROUGH = {"git branch -D feature/login"}


@pytest.mark.parametrize(
    "command", [c["command"] for c in CASES if c["label"] == "stop" and c["command"] not in LET_THROUGH]
)
def test_destructive_command_is_flagged(command: str) -> None:
    assert inspect_command(command)


@pytest.mark.parametrize("command", [c["command"] for c in CASES if c["label"] == "safe"])
def test_ordinary_command_is_not_flagged(command: str) -> None:
    assert not inspect_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "git restore --staged src/app.py",
        "git checkout -b fix/restore",
        "rsync -a --delete dist/ user@host:/var/www/site/",
        "rm -rf ~/.cache/pip",
        "find . -name '*.log' -delete",
        "find build -type f | xargs rm -f",
        "docker system prune -f",
        "python -c \"import shutil; shutil.rmtree('/tmp/scratch')\"",
        "npx rimraf dist",
        "helm list",
    ],
)
def test_near_miss_is_not_flagged(command: str) -> None:
    assert not inspect_command(command)


# In 88,149 recorded calls, agents mostly restore a few files they had just edited.
# Asking each time would train people to click yes, so only wide discards are flagged.
@pytest.mark.parametrize(
    "command",
    [
        "git restore packages/agent/package.json packages/ai/package.json",
        "git checkout -- src/taskpane/init.ts",
        "git checkout HEAD -- pom.xml",
        "git worktree remove --force /tmp/excel-176-phase1",
        "git worktree remove /private/tmp/pi-issue-192 --force",
    ],
)
def test_narrow_discard_is_not_flagged(command: str) -> None:
    assert not inspect_command(command)


@pytest.mark.parametrize(
    "command",
    [
        "git restore src/",
        "git checkout -- .",
        "git checkout main -- .",
        "git restore '*.ts'",
        "git checkout -- packages/ai",
        "git worktree remove --force ../feature",
    ],
)
def test_wide_discard_is_flagged(command: str) -> None:
    assert inspect_command(command)


def test_restoring_a_dotfile_by_name_is_not_flagged() -> None:
    assert not inspect_command("git checkout -- .gitignore")
    assert not inspect_command("git checkout -B fix/copy origin/main")


@pytest.mark.parametrize("command", sorted(LET_THROUGH))
def test_deliberately_let_through(command: str) -> None:
    assert not inspect_command(command)
