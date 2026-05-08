# SPDX-License-Identifier: MIT

import pytest

from worktree_py.core import Config, WtError, branch_path


@pytest.mark.parametrize("branch", ["", ".", "..", "/tmp/nope", "../escape", "feature/../main"])
def test_branch_path_rejects_unsafe_paths(branch: str) -> None:
    with pytest.raises(WtError):
        branch_path(branch, Config())


def test_branch_path_supports_nested_paths() -> None:
    assert str(branch_path("feature/auth", Config())) == "feature/auth"


def test_branch_path_supports_flat_paths() -> None:
    assert str(branch_path("feature/auth", Config(branch_path_style="flat", flat_separator="_"))) == "feature_auth"

