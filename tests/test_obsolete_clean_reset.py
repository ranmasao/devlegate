# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Retained obsolete clean-reset authority must not be replayed."""

import copy

import pytest
from _control_support import Devlegate, git
from test_clean_preview import owner as preview_owner  # noqa: F401
from test_clean_preview import snapshot

from devlegate.runtime_state_validation import DevlegateError


@pytest.fixture
def owner(request):
    return request.getfixturevalue("preview_owner")


@pytest.mark.parametrize("legacy", ["pending", "completed", "receipt"])
def test_obsolete_state_refused_without_effects(owner, legacy):
    state = copy.deepcopy(owner._state)
    if legacy == "receipt":
        state["mutable_receipts"] = {"old": {"method": "clean-apply", "accepted": True}}
    else:
        state["clean_reset_intent"] = {"status": legacy}
    owner._runtime_store.replace(state)
    before = owner._runtime_store.observe()
    resources = snapshot(owner.execution_worktree_root / "work")
    refs = git(owner.repo, "show-ref").stdout
    remote = git(owner.repo, "ls-remote", "origin").stdout

    with pytest.raises(DevlegateError, match="settle it with the admitting runtime"):
        Devlegate(owner.env_file)

    assert owner._runtime_store.observe() == before
    assert snapshot(owner.execution_worktree_root / "work") == resources
    assert git(owner.repo, "show-ref").stdout == refs
    assert git(owner.repo, "ls-remote", "origin").stdout == remote
