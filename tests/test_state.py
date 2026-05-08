# SPDX-License-Identifier: MIT

from pathlib import Path

from worktree_py import state


def test_state_db_migrates_and_round_trips_stash(tmp_path: Path) -> None:
    record = state.StashRecord(
        id="abc123",
        name="auth-wip",
        branch="feature/auth",
        base_commit="f" * 40,
        stash_ref="refs/wt-stash/abc123",
        worktree_path=str(tmp_path / "feature" / "auth"),
        message="wip auth",
        include_untracked=True,
        status_summary=" M app.py",
        tags="auth,wip",
        source="manual",
        created_at=state.utc_now(),
        applied_at=None,
        dropped_at=None,
    )

    with state.connect(tmp_path, immediate=True) as conn:
        state.insert_stash(conn, record)
    with state.connect(tmp_path) as conn:
        rows = state.list_stashes(conn)
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]

    assert state.db_path(tmp_path).exists()
    assert rows == [record]
    assert journal_mode == "wal"
    assert busy_timeout == state.BUSY_TIMEOUT_MS
    assert foreign_keys == 1


def test_state_find_stash_by_id_prefix_and_unique_name(tmp_path: Path) -> None:
    record = state.StashRecord(
        id="abcdef123456",
        name="wip",
        branch="main",
        base_commit="e" * 40,
        stash_ref="refs/wt-stash/abcdef123456",
        worktree_path=None,
        message=None,
        include_untracked=False,
        status_summary=" M README.md",
        tags="docs",
        source="remove",
        created_at=state.utc_now(),
        applied_at=None,
        dropped_at=None,
    )

    with state.connect(tmp_path, immediate=True) as conn:
        state.insert_stash(conn, record)

    with state.connect(tmp_path) as conn:
        assert state.find_stash(conn, "abcdef") == record
        assert state.find_stash(conn, "wip") == record


def test_state_searches_metadata(tmp_path: Path) -> None:
    record = state.StashRecord(
        id="123456abcdef",
        name="checkout cleanup",
        branch="feature/search",
        base_commit="d" * 40,
        stash_ref="refs/wt-stash/123456abcdef",
        worktree_path=None,
        message="save before remove",
        include_untracked=True,
        status_summary="?? scratch.txt",
        tags="auto,remove,scratch",
        source="remove",
        created_at=state.utc_now(),
        applied_at=None,
        dropped_at=None,
    )

    with state.connect(tmp_path, immediate=True) as conn:
        state.insert_stash(conn, record)

    with state.connect(tmp_path) as conn:
        assert state.search_stashes(conn, query="scratch") == [record]
        assert state.search_stashes(conn, branch="feature/search") == [record]
        assert state.search_stashes(conn, tag="remove") == [record]
