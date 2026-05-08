# SPDX-License-Identifier: MIT

import worktree_py


def test_package_imports() -> None:
    assert worktree_py.__version__ == "0.1.0"
