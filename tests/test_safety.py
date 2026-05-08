# SPDX-License-Identifier: MIT

from collections.abc import Callable
from pathlib import Path

from typer.testing import CliRunner

from worktree_py.atomic import atomic_write_text
from worktree_py.cli import app
from worktree_py.fs_safety import UnsafePathError, ensure_safe_write_path
from worktree_py.path_policy import PathPolicyError, validate_portable_path


def test_atomic_write_text_preserves_existing_permissions(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("old\n", encoding="utf-8")
    path.chmod(0o600)

    atomic_write_text(path, "new\n")

    assert path.read_text(encoding="utf-8") == "new\n"
    assert path.stat().st_mode & 0o777 == 0o600


def test_path_policy_rejects_reserved_portable_names() -> None:
    try:
        validate_portable_path("CON")
    except PathPolicyError as exc:
        assert "reserved" in str(exc)
    else:
        raise AssertionError("expected reserved Windows path rejection")


def test_fs_safety_rejects_symlink_write_path(tmp_path: Path) -> None:
    real = tmp_path / "real.txt"
    real.write_text("real\n", encoding="utf-8")
    link = tmp_path / "link.txt"
    link.symlink_to(real)

    try:
        ensure_safe_write_path(link, operation="test write")
    except UnsafePathError as exc:
        assert "symlink" in str(exc)
    else:
        raise AssertionError("expected symlink write rejection")


def test_add_rejects_portable_unsafe_branch_name(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")

    result = runner.invoke(app, ["add", "CON", "-b"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "reserved" in result.output


def test_add_rejects_case_insensitive_target_collision(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    first = runner.invoke(app, ["add", "Feature", "-b"], catch_exceptions=False)
    assert first.exit_code == 0, first.output

    second = runner.invoke(app, ["add", "feature", "-b"], catch_exceptions=False)

    assert second.exit_code == 1
    assert "collides on case-insensitive filesystems" in second.output or "target path already exists" in second.output


def test_config_set_refuses_symlink_target(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
    tmp_path: Path,
) -> None:
    real = tmp_path / "real-config.toml"
    real.write_text("branch_path_style = \"nested\"\n", encoding="utf-8")
    local = wt_project / ".wt" / "config.toml"
    local.symlink_to(real)

    chdir(wt_project / "main")
    result = runner.invoke(app, ["config", "set", "--scope", "local", "branch_path_style", "flat"])

    assert result.exit_code == 1
    assert "symlink" in result.output
    assert real.read_text(encoding="utf-8") == "branch_path_style = \"nested\"\n"
