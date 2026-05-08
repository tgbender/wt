# SPDX-License-Identifier: MIT

from collections.abc import Callable
from pathlib import Path

from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def test_add_applies_wt_templates_to_new_worktree(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    template_dir = wt_project / ".wt" / "templates"
    (template_dir / ".vscode").mkdir(parents=True)
    (template_dir / ".vscode" / "settings.json").write_text('{"editor.formatOnSave": true}\n', encoding="utf-8")
    (template_dir / ".env.example").write_text("DEBUG=1\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["add", "feature/templates", "-b"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert (target / ".vscode" / "settings.json").read_text(encoding="utf-8") == '{"editor.formatOnSave": true}\n'
    assert (target / ".env.example").read_text(encoding="utf-8") == "DEBUG=1\n"
    plan = transactions.latest_plan_for_repo("add", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["template_paths"] == [".env.example", ".vscode/settings.json"]


def test_templates_preserve_file_and_directory_symlinks(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    template_dir = wt_project / ".wt" / "templates"
    real_dir = template_dir / "nested" / "real"
    real_dir.mkdir(parents=True)
    (real_dir / "file.txt").write_text("template\n", encoding="utf-8")
    (template_dir / "nested" / "link-file").symlink_to("real/file.txt")
    (template_dir / "nested" / "link-dir").symlink_to("real", target_is_directory=True)

    chdir(wt_project / "main")
    result = runner.invoke(app, ["add", "feature/template-links", "-b"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert (target / "nested" / "real" / "file.txt").read_text(encoding="utf-8") == "template\n"
    assert (target / "nested" / "link-file").is_symlink()
    assert (target / "nested" / "link-file").readlink() == Path("real/file.txt")
    assert (target / "nested" / "link-dir").is_symlink()
    assert (target / "nested" / "link-dir").readlink() == Path("real")


def test_templates_do_not_overwrite_existing_files(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    template_dir = wt_project / ".wt" / "templates"
    template_dir.mkdir(parents=True)
    (template_dir / "README.md").write_text("template readme\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["add", "feature/no-overwrite", "-b"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert (target / "README.md").read_text(encoding="utf-8") == "# demo\n"


def test_add_branch_from_unborn_new_project_uses_orphan_worktree(
    runner: CliRunner,
    tmp_path: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(tmp_path)
    created = runner.invoke(app, ["new", "empty"], catch_exceptions=False)
    assert created.exit_code == 0, created.output
    project = tmp_path / "empty"

    chdir(project / "main")
    result = runner.invoke(app, ["add", "feature/empty", "-b"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert target == project / "feature" / "empty"
    assert (target / ".git").is_file()


def test_add_without_branch_prompts_for_branch_and_parent(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")

    result = runner.invoke(app, ["add", "-b"], input="feat-prompt\n1\n", catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert target == wt_project / "feat-prompt"
    plan = transactions.latest_plan_for_repo("add", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["branch"] == "feat-prompt"
    assert plan.plan["start_point"] == "main"


def test_add_without_branch_can_prompt_to_create_missing_branch(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")

    result = runner.invoke(app, ["add"], input="feat-create\ny\n1\n", catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert target == wt_project / "feat-create"
    plan = transactions.latest_plan_for_repo("add", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["create"] is True
    assert plan.plan["start_point"] == "main"


def test_add_without_branch_can_prompt_for_orphan_parent(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")

    result = runner.invoke(app, ["add", "-b"], input="feat-orphan\n0\n", catch_exceptions=False)

    assert result.exit_code == 0, result.output
    target = Path(result.stdout.strip().splitlines()[-1])
    assert target == wt_project / "feat-orphan"
    plan = transactions.latest_plan_for_repo("add", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["start_point"] is None
