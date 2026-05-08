# SPDX-License-Identifier: MIT

from collections.abc import Callable
from pathlib import Path

from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def test_config_init_set_get_and_show_global(
    runner: CliRunner,
    tmp_path: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(tmp_path)

    init = runner.invoke(app, ["config", "init"], catch_exceptions=False)
    assert init.exit_code == 0, init.output
    config_path = Path(init.stdout.strip())
    assert config_path.exists()
    init_plan = transactions.latest_plan_for_repo("config-init", config_path.parent, states=("applied",))
    assert init_plan is not None

    set_result = runner.invoke(
        app,
        ["config", "set", "branch_path_style", "flat"],
        catch_exceptions=False,
    )
    assert set_result.exit_code == 0, set_result.output
    set_plan = transactions.latest_plan_for_repo("config-set", config_path.parent, states=("applied",))
    assert set_plan is not None
    assert set_plan.plan["key"] == "branch_path_style"

    get_result = runner.invoke(app, ["config", "get", "branch_path_style"], catch_exceptions=False)
    assert get_result.exit_code == 0, get_result.output
    assert get_result.stdout.strip() == "flat"

    show = runner.invoke(app, ["config", "show"], catch_exceptions=False)
    assert show.exit_code == 0, show.output
    assert 'branch_path_style = "flat"' in show.stdout


def test_project_local_config_overrides_global_for_add_paths(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    local_init = runner.invoke(app, ["config", "init", "--scope", "local"], catch_exceptions=False)
    assert local_init.exit_code == 0, local_init.output
    assert (wt_project / ".wt" / "config.toml").exists()
    assert runner.invoke(app, ["config", "set", "--scope", "local", "branch_path_style", "flat"]).exit_code == 0
    assert runner.invoke(app, ["config", "set", "--scope", "local", "flat_separator", "-"]).exit_code == 0

    added = runner.invoke(app, ["add", "feature/auth", "-b"], catch_exceptions=False)

    assert added.exit_code == 0, added.output
    assert Path(added.stdout.strip()) == wt_project / "feature-auth"
    path = runner.invoke(app, ["config", "path", "--scope", "local"], catch_exceptions=False)
    assert path.exit_code == 0, path.output
    assert Path(path.stdout.strip()) == wt_project / ".wt" / "config.toml"


def test_tracked_config_overrides_global(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    assert runner.invoke(app, ["config", "set", "branch_path_style", "flat"]).exit_code == 0
    tracked = runner.invoke(app, ["config", "set", "--scope", "tracked", "branch_path_style", "nested"])
    assert tracked.exit_code == 0, tracked.output

    get_result = runner.invoke(app, ["config", "get", "branch_path_style"], catch_exceptions=False)

    assert get_result.exit_code == 0
    assert get_result.stdout.strip() == "nested"
