# SPDX-License-Identifier: MIT

import os
import sqlite3
from collections.abc import Callable
from pathlib import Path

from conftest import git
from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def db_rows(project: Path, table: str) -> list[sqlite3.Row]:
    conn = sqlite3.connect(project / ".wt" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(f"SELECT * FROM {table}").fetchall()
    finally:
        conn.close()


def test_doctor_records_worktree_git_internals(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    snapshots = db_rows(wt_project, "worktree_snapshots")
    assert len(snapshots) == 1
    snapshot = snapshots[0]
    assert snapshot["path"] == str(wt_project / "main")
    assert snapshot["branch"] == "main"
    assert snapshot["git_file"].startswith("gitdir: ")
    assert snapshot["git_dir"]
    assert snapshot["common_dir"] == str((wt_project / ".bare").resolve())
    assert snapshot["index_path"]
    assert snapshot["hooks_path"]
    assert snapshot["is_current"] == 1
    assert db_rows(wt_project, "doctor_findings") == []
    plan = transactions.latest_plan_for_repo("doctor", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["snapshot_count"] == 1


def test_doctor_detects_missing_worktree_git_file_and_records_finding(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    (wt_project / "main" / ".git").unlink()

    chdir(wt_project)
    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "missing-worktree-git" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "missing-worktree-git" for row in findings)


def test_doctor_warns_for_missing_pre_commit_hook(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    (wt_project / "main" / ".pre-commit-config.yaml").write_text("repos: []\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "missing-pre-commit-hook" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "missing-pre-commit-hook" for row in findings)


def test_doctor_warns_for_non_executable_pre_commit_hook(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    hook = wt_project / ".bare" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    os.chmod(hook, 0o644)

    chdir(wt_project / "main")
    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "pre-commit-not-executable" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "pre-commit-not-executable" for row in findings)


def test_doctor_warns_for_normal_git_stash_entries(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "README.md").write_text("normal stash\n", encoding="utf-8")
    git(wt_project / "main", "stash", "push", "-m", "normal")

    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 0
    assert "normal-git-stash" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "normal-git-stash" for row in findings)


def test_doctor_detects_missing_cas_object(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "large.bin").write_bytes(b"x" * (4 * 1024 * 1024 + 1))
    save = runner.invoke(app, ["stash", "save", "large-cas", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    stash_file = db_rows(wt_project, "stash_files")[0]
    digest = stash_file["digest"]
    (wt_project / ".wt" / "objects" / "sha256" / digest[:2] / digest).unlink()

    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "missing-cas-object" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "missing-cas-object" for row in findings)


def test_doctor_detects_missing_stash_patch(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "README.md").write_text("tracked patch\n", encoding="utf-8")
    save = runner.invoke(app, ["stash"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    patch = db_rows(wt_project, "stash_patches")[0]
    (wt_project / ".wt" / patch["path"]).unlink()

    result = runner.invoke(app, ["doctor"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "missing-stash-patch" in result.output
    findings = db_rows(wt_project, "doctor_findings")
    assert any(row["code"] == "missing-stash-patch" for row in findings)
