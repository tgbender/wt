# SPDX-License-Identifier: MIT

import sqlite3
from collections.abc import Callable
from pathlib import Path

from conftest import git
from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def normal_state_stash_rows(repo: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(repo / ".git" / "worktree-py" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM stashes ORDER BY created_at DESC").fetchall()
    finally:
        conn.close()


def test_deinit_converts_single_clean_worktree_to_normal_checkout(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    assert (wt_project / ".wt" / "repo.db").is_file()

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert Path(result.stdout.strip()) == wt_project
    assert (wt_project / ".git").is_dir()
    assert not (wt_project / ".bare").exists()
    assert not (wt_project / ".wt").exists()
    assert (wt_project / ".git" / "worktree-py" / "repo.db").is_file()
    assert not (wt_project / "main").exists()
    assert (wt_project / "README.md").read_text(encoding="utf-8") == "# demo\n"
    assert git(wt_project, "rev-parse", "--is-inside-work-tree").stdout.strip() == "true"
    assert git(wt_project, "status", "--porcelain").stdout == ""
    assert transactions.db_path().is_file()
    tx = transactions.latest_for_repo("deinit", wt_project, states=("committed",))
    assert tx is not None
    assert tx.state == "committed"


def test_deinit_dry_run_does_not_mutate(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "--dry-run"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / ".git").is_file()
    assert (wt_project / ".wt").is_dir()
    assert (wt_project / "main").is_dir()


def test_deinit_from_selected_worktree_uses_current_branch(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    add = runner.invoke(app, ["add", "feature/promote", "-b"], catch_exceptions=False)
    assert add.exit_code == 0, add.output
    promoted = Path(add.stdout.strip())
    (promoted / "README.md").write_text("# promoted\n", encoding="utf-8")

    chdir(promoted)
    result = runner.invoke(app, ["deinit", "-y", "--stash-dirty", "--remove-extra"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert Path(result.stdout.strip()) == wt_project
    assert (wt_project / ".git").is_dir()
    assert (wt_project / "README.md").read_text(encoding="utf-8") == "# demo\n"
    rows = normal_state_stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["branch"] == "feature/promote"


def test_deinit_plan_apply_from_selected_worktree_uses_current_branch(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    plan = runner.invoke(app, ["deinit", "--plan"], catch_exceptions=False)
    assert plan.exit_code == 0, plan.output
    assert "plan " in plan.stdout

    apply = runner.invoke(app, ["deinit", "--apply", "-y"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert (wt_project / ".git").is_dir()
    assert (wt_project / "README.md").read_text(encoding="utf-8") == "# demo\n"


def test_deinit_plan_then_apply_plan(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    plan = runner.invoke(app, ["deinit", "--plan"], catch_exceptions=False)

    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]
    saved = transactions.get_plan(plan_id)
    assert saved is not None
    assert saved.kind == "deinit"
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / "main").is_dir()

    apply = runner.invoke(app, ["deinit", "--apply-plan", plan_id, "-y"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert (wt_project / ".git").is_dir()
    assert not (wt_project / ".bare").exists()
    assert (wt_project / "README.md").read_text(encoding="utf-8") == "# demo\n"
    applied = transactions.get_plan(plan_id)
    assert applied is not None
    assert applied.state == "applied"


def test_deinit_apply_uses_latest_planned_operation(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    plan = runner.invoke(app, ["deinit", "--plan"], catch_exceptions=False)
    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]

    apply = runner.invoke(app, ["deinit", "--apply", "-y"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert (wt_project / ".git").is_dir()
    applied = transactions.get_plan(plan_id)
    assert applied is not None
    assert applied.state == "applied"


def test_deinit_apply_plan_refuses_if_state_changes(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    plan = runner.invoke(app, ["deinit", "--plan"], catch_exceptions=False)
    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]
    (wt_project / "main" / "new.txt").write_text("changed\n", encoding="utf-8")

    result = runner.invoke(app, ["deinit", "--apply-plan", plan_id, "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "dirty selected worktree" in result.output
    assert (wt_project / ".bare").is_dir()


def test_deinit_refuses_multiple_worktrees(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    add = runner.invoke(app, ["add", "feature/extra", "-b"], catch_exceptions=False)
    assert add.exit_code == 0, add.output

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "multiple worktrees" in result.output
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / ".git").is_file()


def test_deinit_refuses_dirty_worktree(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    (wt_project / "main" / "README.md").write_text("dirty\n", encoding="utf-8")

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "dirty selected worktree" in result.output
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / ".git").is_file()


def test_deinit_stashes_dirty_selected_worktree(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    (wt_project / "main" / "README.md").write_text("dirty selected\n", encoding="utf-8")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y", "--stash-dirty"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert (wt_project / ".git").is_dir()
    assert (wt_project / "README.md").read_text(encoding="utf-8") == "# demo\n"
    rows = normal_state_stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["branch"] == "main"
    assert rows[0]["source"] == "deinit"
    assert "scratch.txt" in rows[0]["status_summary"]
    assert git(wt_project, "show-ref", "--verify", rows[0]["stash_ref"]).returncode == 0


def test_deinit_stashes_and_preserves_extra_worktrees(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    add = runner.invoke(app, ["add", "feature/extra", "-b"], catch_exceptions=False)
    assert add.exit_code == 0, add.output
    extra = Path(add.stdout.strip())
    (extra / "README.md").write_text("dirty extra\n", encoding="utf-8")
    (extra / "extra.txt").write_text("extra\n", encoding="utf-8")

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y", "--stash-dirty", "--remove-extra"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert (wt_project / ".git").is_dir()
    assert not extra.exists()
    preserved = wt_project.parent / "demo-preserved-worktrees" / "feature" / "extra"
    assert preserved.is_dir()
    rows = normal_state_stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["branch"] == "feature/extra"
    assert rows[0]["source"] == "deinit"
    assert "extra.txt" in rows[0]["status_summary"]
    assert "deinit" in rows[0]["tags"]
    assert git(wt_project, "worktree", "list", "--porcelain").stdout.count("worktree ") == 1


def test_deinit_prompts_before_stashing_large_files(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    (wt_project / "main" / "large.bin").write_bytes(b"x" * (4 * 1024 * 1024 + 1))

    chdir(wt_project)
    result = runner.invoke(app, ["deinit", "-y", "--stash-dirty"], input="n\n", catch_exceptions=False)

    assert result.exit_code == 1
    assert "large files detected" in result.output
    assert (wt_project / ".bare").is_dir()


def test_deinit_failure_after_move_git_can_abort(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    result = runner.invoke(
        app,
        ["deinit", "-y"],
        env={"WT_DEINIT_FAIL_AFTER": "move-git"},
        catch_exceptions=False,
    )

    assert result.exit_code == 1
    assert "wt abort" in result.output
    assert (wt_project / ".git").is_dir()
    assert not (wt_project / ".bare").exists()
    assert (wt_project / ".wt-deinit.json").is_file()

    abort = runner.invoke(app, ["abort"], catch_exceptions=False)

    assert abort.exit_code == 0, abort.output
    assert (wt_project / ".git").is_file()
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / ".wt").is_dir()
    assert (wt_project / "main" / "README.md").read_text(encoding="utf-8") == "# demo\n"
    assert not (wt_project / "README.md").exists()
    assert not (wt_project / ".wt-deinit.json").exists()
    assert git(wt_project / "main", "status", "--porcelain").stdout == ""


def test_deinit_failure_after_move_selected_can_abort(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project)
    result = runner.invoke(
        app,
        ["deinit", "-y"],
        env={"WT_DEINIT_FAIL_AFTER": "move-selected"},
        catch_exceptions=False,
    )

    assert result.exit_code == 1
    assert (wt_project / "README.md").is_file()
    assert not (wt_project / "main" / "README.md").exists()

    abort = runner.invoke(app, ["abort"], catch_exceptions=False)

    assert abort.exit_code == 0, abort.output
    assert (wt_project / ".git").is_file()
    assert (wt_project / ".bare").is_dir()
    assert (wt_project / ".wt").is_dir()
    assert (wt_project / "main" / "README.md").read_text(encoding="utf-8") == "# demo\n"
    assert not (wt_project / "README.md").exists()
    assert git(wt_project / "main", "status", "--porcelain").stdout == ""
