# SPDX-License-Identifier: MIT

import sqlite3
from collections.abc import Callable
from pathlib import Path

from conftest import git
from typer.testing import CliRunner

from worktree_py import transactions
from worktree_py.cli import app


def add_feature_worktree(runner: CliRunner, project: Path, chdir: Callable[[Path], None], branch: str) -> Path:
    chdir(project / "main")
    result = runner.invoke(app, ["add", branch, "-b"], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return Path(result.stdout.strip())


def stash_rows(project: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(project / ".wt" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM stashes ORDER BY created_at DESC").fetchall()
    finally:
        conn.close()


def stash_patch_rows(project: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(project / ".wt" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM stash_patches ORDER BY stash_id").fetchall()
    finally:
        conn.close()


def test_remove_force_auto_stashes_dirty_tracked_and_untracked(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    feature = add_feature_worktree(runner, wt_project, chdir, "feature/dirty")
    (feature / "README.md").write_text("dirty\n", encoding="utf-8")
    (feature / "scratch.txt").write_text("scratch\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove", "feature/dirty", "-f"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert not feature.exists()
    rows = stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["branch"] == "feature/dirty"
    assert rows[0]["source"] == "remove"
    assert "auto" in rows[0]["tags"]
    assert "scratch.txt" in rows[0]["status_summary"]
    assert git(wt_project, "--git-dir", ".bare", "show-ref", "--verify", rows[0]["stash_ref"]).returncode == 0
    remove_plan = transactions.latest_plan_for_repo("remove", wt_project, states=("applied",))
    assert remove_plan is not None
    assert remove_plan.plan["stash"]["include_untracked"] is True
    stash_plan = transactions.latest_plan_for_repo("stash-save", wt_project, states=("applied",))
    assert stash_plan is not None
    assert stash_plan.plan["source"] == "remove"

    search = runner.invoke(app, ["stash", "search", "scratch"], catch_exceptions=False)
    assert search.exit_code == 0, search.output
    assert "remove" in search.stdout


def test_remove_force_auto_stashes_ignored_files(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    feature = add_feature_worktree(runner, wt_project, chdir, "feature/ignored")
    (feature / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (feature / "ignored.txt").write_text("ignored\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove", "feature/ignored", "-f"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    rows = stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["branch"] == "feature/ignored"
    assert "!! ignored.txt" in rows[0]["status_summary"]


def test_remove_discard_does_not_create_stash(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    feature = add_feature_worktree(runner, wt_project, chdir, "feature/discard")
    (feature / "README.md").write_text("discard me\n", encoding="utf-8")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove", "feature/discard", "--discard"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert not feature.exists()
    assert stash_rows(wt_project) == []


def test_remove_without_branch_prompts_for_selection(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    feature = add_feature_worktree(runner, wt_project, chdir, "feature/select")

    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove"], input="1\n", catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert "Select Worktree To Remove" in result.stdout
    assert not feature.exists()


def test_remove_without_branch_has_no_choices_when_only_current_worktree(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "no removable worktrees" in result.output


def test_remove_refuses_current_worktree(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    result = runner.invoke(app, ["remove", "main"], catch_exceptions=False)

    assert result.exit_code == 1
    assert "current directory" in result.output


def test_stash_pop_marks_record_dropped_after_apply(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "README.md").write_text("stashed\n", encoding="utf-8")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")
    save = runner.invoke(
        app,
        ["stash", "save", "manual-wip", "-u", "-m", "manual message", "-t", "manual"],
        catch_exceptions=False,
    )
    assert save.exit_code == 0, save.output
    assert git(wt_project / "main", "status", "--porcelain").stdout == ""

    pop = runner.invoke(app, ["stash", "pop", "manual-wip"], catch_exceptions=False)

    assert pop.exit_code == 0, pop.output
    assert (wt_project / "main" / "scratch.txt").read_text(encoding="utf-8") == "scratch\n"
    rows = stash_rows(wt_project)
    assert rows[0]["applied_at"] is not None
    assert rows[0]["dropped_at"] is not None
    assert rows[0]["name"] == "manual-wip"
    assert stash_patch_rows(wt_project)[0]["stash_id"] == rows[0]["id"]
    assert git(wt_project, "--git-dir", ".bare", "show-ref", "--verify", rows[0]["stash_ref"]).returncode == 0
    assert runner.invoke(app, ["stash", "list"], catch_exceptions=False).stdout.count("manual-wip") == 0
    assert runner.invoke(app, ["stash", "list", "--all"], catch_exceptions=False).exit_code == 0
    plan = transactions.latest_plan_for_repo("stash-pop", wt_project, states=("applied",))
    assert plan is not None
    assert plan.plan["stash_id"] == rows[0]["id"]


def test_bare_stash_auto_saves_with_untracked_and_metadata(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "README.md").write_text("dirty\n", encoding="utf-8")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")

    result = runner.invoke(app, ["stash"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    assert git(wt_project / "main", "status", "--porcelain").stdout == ""
    rows = stash_rows(wt_project)
    assert len(rows) == 1
    assert result.stdout.strip() == rows[0]["id"]
    assert rows[0]["branch"] == "main"
    assert rows[0]["base_commit"]
    assert rows[0]["created_at"]
    assert rows[0]["include_untracked"] == 1
    assert "scratch.txt" in rows[0]["status_summary"]
    patches = stash_patch_rows(wt_project)
    assert len(patches) == 1
    assert patches[0]["stash_id"] == rows[0]["id"]
    patch_path = wt_project / ".wt" / patches[0]["path"]
    assert patch_path.is_file()
    assert b"README.md" in patch_path.read_bytes()


def test_bare_stash_can_save_tracked_only_with_options(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "README.md").write_text("dirty\n", encoding="utf-8")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")

    result = runner.invoke(
        app,
        ["stash", "--name", "tracked-wip", "--message", "tracked only", "--tag", "manual", "--tracked-only"],
        catch_exceptions=False,
    )

    assert result.exit_code == 0, result.output
    assert (wt_project / "main" / "scratch.txt").read_text(encoding="utf-8") == "scratch\n"
    rows = stash_rows(wt_project)
    assert len(rows) == 1
    assert rows[0]["name"] == "tracked-wip"
    assert rows[0]["message"] == "tracked only"
    assert rows[0]["tags"] == "manual"
    assert rows[0]["include_untracked"] == 0


def test_stash_pop_refuses_already_applied_stash(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")
    save = runner.invoke(app, ["stash", "save", "apply-once", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    apply = runner.invoke(app, ["stash", "apply", "apply-once"], catch_exceptions=False)
    assert apply.exit_code == 0, apply.output

    pop = runner.invoke(app, ["stash", "pop", "apply-once"], catch_exceptions=False)

    assert pop.exit_code == 1
    assert "already been applied" in pop.output


def test_stash_apply_twice_and_pop_after_apply_are_refused(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")
    save = runner.invoke(app, ["stash", "save", "strict-apply", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    apply = runner.invoke(app, ["stash", "apply", "strict-apply"], catch_exceptions=False)
    assert apply.exit_code == 0, apply.output

    apply_again = runner.invoke(app, ["stash", "apply", "strict-apply"], catch_exceptions=False)
    pop = runner.invoke(app, ["stash", "pop", "strict-apply"], catch_exceptions=False)

    assert apply_again.exit_code == 1
    assert "already been applied" in apply_again.output
    assert "wt stash drop" in apply_again.output
    assert pop.exit_code == 1
    assert "already been applied" in pop.output


def test_stash_duplicate_names_are_ambiguous_until_id_selected(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "one.txt").write_text("one\n", encoding="utf-8")
    first = runner.invoke(app, ["stash", "save", "dup", "-u"], catch_exceptions=False)
    assert first.exit_code == 0, first.output
    (wt_project / "main" / "two.txt").write_text("two\n", encoding="utf-8")
    second = runner.invoke(app, ["stash", "save", "dup", "-u"], catch_exceptions=False)
    assert second.exit_code == 0, second.output
    assert "not unique" in second.output

    apply = runner.invoke(app, ["stash", "apply", "dup"], catch_exceptions=False)
    drop = runner.invoke(app, ["stash", "drop", "dup"], catch_exceptions=False)

    assert apply.exit_code == 1
    assert "ambiguous" in apply.output
    assert drop.exit_code == 1
    assert "ambiguous" in drop.output


def test_stash_drop_hides_name_but_id_reports_dropped(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "scratch.txt").write_text("scratch\n", encoding="utf-8")
    save = runner.invoke(app, ["stash", "save", "drop-selector", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    row = stash_rows(wt_project)[0]
    stash_id = row["id"]
    drop = runner.invoke(app, ["stash", "drop", "drop-selector"], catch_exceptions=False)
    assert drop.exit_code == 0, drop.output

    by_name = runner.invoke(app, ["stash", "apply", "drop-selector"], catch_exceptions=False)
    by_id = runner.invoke(app, ["stash", "apply", stash_id], catch_exceptions=False)

    assert git(wt_project, "--git-dir", ".bare", "show-ref", "--verify", row["stash_ref"]).returncode == 0
    assert by_name.exit_code == 1
    assert "stash not found" in by_name.output
    assert by_id.exit_code == 1
    assert "has been dropped" in by_id.output
    assert "--dropped" in by_id.output


def test_dropped_stash_can_be_recovered_by_id(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "recover.txt").write_text("recover\n", encoding="utf-8")
    save = runner.invoke(app, ["stash", "save", "recoverable", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    row = stash_rows(wt_project)[0]
    drop = runner.invoke(app, ["stash", "drop", "recoverable"], catch_exceptions=False)
    assert drop.exit_code == 0, drop.output

    recover = runner.invoke(app, ["stash", "apply", row["id"], "--dropped"], catch_exceptions=False)

    assert recover.exit_code == 0, recover.output
    assert (wt_project / "main" / "recover.txt").read_text(encoding="utf-8") == "recover\n"
    assert git(wt_project, "--git-dir", ".bare", "show-ref", "--verify", row["stash_ref"]).returncode == 0


def test_popped_stash_can_be_recovered_by_id_after_cleanup(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / "recover-pop.txt").write_text("recover\n", encoding="utf-8")
    save = runner.invoke(app, ["stash", "save", "recoverable-pop", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    row = stash_rows(wt_project)[0]
    pop = runner.invoke(app, ["stash", "pop", "recoverable-pop"], catch_exceptions=False)
    assert pop.exit_code == 0, pop.output
    (wt_project / "main" / "recover-pop.txt").unlink()

    recover = runner.invoke(app, ["stash", "apply", row["id"], "--dropped"], catch_exceptions=False)

    assert recover.exit_code == 0, recover.output
    assert (wt_project / "main" / "recover-pop.txt").read_text(encoding="utf-8") == "recover\n"
    assert git(wt_project, "--git-dir", ".bare", "show-ref", "--verify", row["stash_ref"]).returncode == 0


def test_stash_save_stores_large_untracked_file_in_cas_and_restores_it(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    large = wt_project / "main" / "large.bin"
    large.write_bytes(b"x" * (4 * 1024 * 1024 + 1))

    save = runner.invoke(app, ["stash", "save", "large-cas", "-u"], catch_exceptions=False)

    assert save.exit_code == 0, save.output
    assert not large.exists()
    rows = stash_rows(wt_project)
    assert rows[0]["name"] == "large-cas"
    conn = sqlite3.connect(wt_project / ".wt" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        files = conn.execute("SELECT * FROM stash_files WHERE stash_id = ?", (rows[0]["id"],)).fetchall()
        assert len(files) == 1
        assert files[0]["kind"] == "cas"
        digest = files[0]["digest"]
    finally:
        conn.close()
    assert (wt_project / ".wt" / "objects" / "sha256" / digest[:2] / digest).is_file()

    apply = runner.invoke(app, ["stash", "apply", "large-cas"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert large.read_bytes() == b"x" * (4 * 1024 * 1024 + 1)


def test_stash_save_captures_large_ignored_file_in_cas(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / ".gitignore").write_text("large-ignored.bin\n", encoding="utf-8")
    large = wt_project / "main" / "large-ignored.bin"
    large.write_bytes(b"i" * (4 * 1024 * 1024 + 1))

    save = runner.invoke(app, ["stash", "save", "ignored-cas", "-u"], catch_exceptions=False)

    assert save.exit_code == 0, save.output
    assert not large.exists()
    rows = stash_rows(wt_project)
    assert rows[0]["name"] == "ignored-cas"
    assert "!! large-ignored.bin" in rows[0]["status_summary"]
    conn = sqlite3.connect(wt_project / ".wt" / "repo.db")
    conn.row_factory = sqlite3.Row
    try:
        files = conn.execute("SELECT * FROM stash_files WHERE stash_id = ?", (rows[0]["id"],)).fetchall()
        assert len(files) == 1
        assert files[0]["kind"] == "cas"
        assert files[0]["original_path"] == "large-ignored.bin"
    finally:
        conn.close()

    apply = runner.invoke(app, ["stash", "apply", "ignored-cas"], catch_exceptions=False)

    assert apply.exit_code == 0, apply.output
    assert large.read_bytes() == b"i" * (4 * 1024 * 1024 + 1)


def test_stash_apply_refuses_to_overwrite_existing_cas_restore_target(
    runner: CliRunner,
    wt_project: Path,
    chdir: Callable[[Path], None],
) -> None:
    chdir(wt_project / "main")
    (wt_project / "main" / ".gitignore").write_text("conflict.bin\n", encoding="utf-8")
    large = wt_project / "main" / "conflict.bin"
    large.write_bytes(b"c" * (4 * 1024 * 1024 + 1))
    save = runner.invoke(app, ["stash", "save", "conflict-cas", "-u"], catch_exceptions=False)
    assert save.exit_code == 0, save.output
    large.write_bytes(b"existing\n")

    apply = runner.invoke(app, ["stash", "apply", "conflict-cas"], catch_exceptions=False)

    assert apply.exit_code == 1
    assert "refusing to overwrite existing file while restoring CAS object" in apply.output
    assert large.read_bytes() == b"existing\n"
