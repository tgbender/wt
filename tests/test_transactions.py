# SPDX-License-Identifier: MIT

from pathlib import Path

import pytest

from worktree_py import transactions


def test_transactions_db_uses_platformdirs_and_wal(tmp_path: Path) -> None:
    with transactions.connect() as conn:
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        busy_timeout = conn.execute("PRAGMA busy_timeout").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_keys").fetchone()[0]
        schema_version = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()[0]

    assert transactions.db_path().is_file()
    assert transactions.db_path().name == "transactions.db"
    assert "worktree-py" in transactions.db_path().parts
    assert journal_mode == "wal"
    assert busy_timeout == transactions.BUSY_TIMEOUT_MS
    assert foreign_keys == 1
    assert schema_version == str(transactions.SCHEMA_VERSION)


def test_transaction_begin_acquires_repo_lock_until_terminal_state(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    tx = transactions.begin("deinit", repo, {"version": 1})

    with pytest.raises(transactions.TransactionBusy):
        transactions.begin("init", repo, {"version": 1})

    transactions.set_state(tx.id, "committed")
    next_tx = transactions.begin("init", repo, {"version": 1})

    assert next_tx.kind == "init"
    transactions.set_state(next_tx.id, "rolled_back")


def test_failed_transaction_keeps_repo_lock_until_rollback(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    tx = transactions.begin("deinit", repo, {"version": 1})
    transactions.set_state(tx.id, "failed")

    with pytest.raises(transactions.TransactionBusy):
        transactions.begin("deinit", repo, {"version": 1})

    transactions.set_state(tx.id, "rolled_back")
    next_tx = transactions.begin("deinit", repo, {"version": 1})

    assert next_tx.state == "running"
    transactions.set_state(next_tx.id, "committed")
