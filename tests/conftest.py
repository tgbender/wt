# SPDX-License-Identifier: MIT

from __future__ import annotations

import subprocess
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from worktree_py.cli import app


@pytest.fixture
def runner() -> CliRunner:
    return CliRunner()


@pytest.fixture(autouse=True)
def isolated_user_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local" / "share"))


@pytest.fixture
def chdir(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[Path], None]]:
    def _chdir(path: Path) -> None:
        monkeypatch.chdir(path)

    yield _chdir


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        capture_output=True,
        check=check,
    )


def configure_git_user(repo: Path) -> None:
    git(repo, "config", "user.email", "test@example.test")
    git(repo, "config", "user.name", "Test User")


def commit_file(repo: Path, relative_path: str, content: str = "content\n") -> None:
    path = repo / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    git(repo, "add", relative_path)
    git(repo, "commit", "-m", f"add {relative_path}")


@pytest.fixture
def normal_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "normal"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    configure_git_user(repo)
    commit_file(repo, "README.md", "# test\n")
    return repo


@pytest.fixture
def wt_project(tmp_path: Path, runner: CliRunner, chdir: Callable[[Path], None]) -> Path:
    chdir(tmp_path)
    result = runner.invoke(app, ["new", "demo"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    main = tmp_path / "demo" / "main"
    configure_git_user(main)
    commit_file(main, "README.md", "# demo\n")
    return tmp_path / "demo"


@pytest.fixture(autouse=True)
def stable_git_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Test User")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "test@example.test")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Test User")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "test@example.test")
    monkeypatch.setenv("LC_ALL", "C")
    # Keep tests independent from whatever directory the user ran pytest from.
    monkeypatch.delenv("GIT_DIR", raising=False)
    monkeypatch.delenv("GIT_WORK_TREE", raising=False)
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
