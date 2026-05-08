# SPDX-License-Identifier: MIT

from collections.abc import Callable
from pathlib import Path

from conftest import git
from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def test_init_converts_clean_repo_and_preserves_untracked_ignored_and_symlink(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    git(normal_repo, "add", ".gitignore")
    git(normal_repo, "commit", "-m", "add gitignore")
    (normal_repo / "notes.txt").write_text("untracked\n", encoding="utf-8")
    (normal_repo / ".env").write_text("secret\n", encoding="utf-8")
    (normal_repo / "README-link.md").symlink_to("README.md")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert (normal_repo / ".bare").is_dir()
    assert (normal_repo / ".wt" / "repo.db").is_file()
    assert (normal_repo / ".git").read_text(encoding="utf-8") == "gitdir: ./.bare\n"
    assert (normal_repo / "main" / "README.md").read_text(encoding="utf-8") == "# test\n"
    assert (normal_repo / "main" / "notes.txt").read_text(encoding="utf-8") == "untracked\n"
    assert (normal_repo / "main" / ".env").read_text(encoding="utf-8") == "secret\n"
    assert (normal_repo / "main" / "README-link.md").is_symlink()
    assert git(normal_repo / "main", "status", "--porcelain").stdout == "?? README-link.md\n?? notes.txt\n"

    chdir(normal_repo / "main")
    doctor = runner.invoke(app, ["doctor"], catch_exceptions=False)
    assert doctor.exit_code == 0, doctor.output


def test_init_dry_run_does_not_mutate_repo(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(normal_repo)
    result = runner.invoke(app, ["init", "--dry-run"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()
    assert not (normal_repo / "main").exists()


def test_init_plan_then_apply_plan(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(normal_repo)
    plan = runner.invoke(app, ["init", "--plan"], catch_exceptions=False)

    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]
    saved = transactions.get_plan(plan_id)
    assert saved is not None
    assert saved.kind == "init"
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()

    apply = runner.invoke(app, ["init", "--apply-plan", plan_id, "-y"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert (normal_repo / ".bare").is_dir()
    assert (normal_repo / "main" / "README.md").read_text(encoding="utf-8") == "# test\n"
    applied = transactions.get_plan(plan_id)
    assert applied is not None
    assert applied.state == "applied"


def test_init_apply_uses_latest_planned_operation(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(normal_repo)
    plan = runner.invoke(app, ["init", "--plan"], catch_exceptions=False)
    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]

    apply = runner.invoke(app, ["init", "--apply", "-y"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert (normal_repo / ".bare").is_dir()
    applied = transactions.get_plan(plan_id)
    assert applied is not None
    assert applied.state == "applied"


def test_init_apply_plan_refuses_if_state_changes(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(normal_repo)
    plan = runner.invoke(app, ["init", "--plan"], catch_exceptions=False)
    assert plan.exit_code == 0, plan.output
    plan_id = plan.stdout.splitlines()[0].split()[1]
    (normal_repo / "main").mkdir()

    result = runner.invoke(app, ["init", "--apply-plan", plan_id, "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "target worktree path already exists" in result.output
    assert (normal_repo / ".git").is_dir()


def test_init_rejects_dirty_tracked_file_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / "README.md").write_text("dirty\n", encoding="utf-8")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "unstaged tracked changes" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()
    assert (normal_repo / "README.md").read_text(encoding="utf-8") == "dirty\n"


def test_init_rejects_staged_change_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / "README.md").write_text("staged\n", encoding="utf-8")
    git(normal_repo, "add", "README.md")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "staged changes" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_existing_worktrees_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    tmp_path: Path,
    chdir: Callable[[Path], None],
) -> None:
    git(normal_repo, "worktree", "add", str(tmp_path / "other"))

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "already has worktrees" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_existing_target_path_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / "main").mkdir()

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "target worktree path already exists" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_active_merge_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / ".git" / "MERGE_HEAD").write_text("0" * 40, encoding="utf-8")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "active merge" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_sparse_checkout_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    git(normal_repo, "config", "core.sparseCheckout", "true")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "sparse checkout" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_submodules_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / ".gitmodules").write_text("[submodule \"vendor/lib\"]\n", encoding="utf-8")
    git(normal_repo, "add", ".gitmodules")
    git(normal_repo, "commit", "-m", "add gitmodules")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "submodules" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_nested_git_repo_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    nested = normal_repo / "vendor" / "lib"
    nested.mkdir(parents=True)
    git(nested, "init", "-b", "main")

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "nested git repository" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_rejects_wt_metadata_conflict_without_mutating(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / ".wt").mkdir()

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert ".wt already exists" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()


def test_init_failure_after_staging_can_abort_and_restore(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / "notes.txt").write_text("untracked\n", encoding="utf-8")

    chdir(normal_repo)
    failed = runner.invoke(app, ["init", "-y"], env={"WT_INIT_FAIL_AFTER": "staged"}, catch_exceptions=False)
    assert failed.exit_code == 1
    assert "simulated wt init failure after staged" in failed.output
    assert "recovery: run `wt abort`" in failed.output
    assert (normal_repo / ".wt-init.json").is_file()
    assert (normal_repo / ".wt-init-preserve" / "README.md").is_file()

    abort = runner.invoke(app, ["abort"], catch_exceptions=False)

    assert abort.exit_code == 0, abort.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()
    assert not (normal_repo / ".wt-init.json").exists()
    assert not (normal_repo / ".wt-init-preserve").exists()
    assert (normal_repo / "README.md").read_text(encoding="utf-8") == "# test\n"
    assert (normal_repo / "notes.txt").read_text(encoding="utf-8") == "untracked\n"
    assert git(normal_repo, "status", "--porcelain").stdout == "?? notes.txt\n"


def test_init_failure_after_git_move_can_abort_and_restore(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(normal_repo)
    failed = runner.invoke(app, ["init", "-y"], env={"WT_INIT_FAIL_AFTER": "git-moved"}, catch_exceptions=False)
    assert failed.exit_code == 1
    assert (normal_repo / ".git").is_file()
    assert (normal_repo / ".bare").is_dir()

    abort = runner.invoke(app, ["abort"], catch_exceptions=False)

    assert abort.exit_code == 0, abort.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()
    assert not (normal_repo / ".wt-init.json").exists()
    assert (normal_repo / "README.md").read_text(encoding="utf-8") == "# test\n"
    assert git(normal_repo, "status", "--porcelain").stdout == ""


def test_init_refuses_when_incomplete_manifest_exists(
    runner: CliRunner,
    normal_repo: Path,
    chdir: Callable[[Path], None],
) -> None:
    (normal_repo / ".wt-init.json").write_text(
        '{"version": 1, "branch": "main", "root": ".", "target": "main", "staging": ".wt-init-preserve"}\n',
        encoding="utf-8",
    )

    chdir(normal_repo)
    result = runner.invoke(app, ["init", "-y"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "incomplete wt init detected" in result.output
    assert (normal_repo / ".git").is_dir()
    assert not (normal_repo / ".bare").exists()
