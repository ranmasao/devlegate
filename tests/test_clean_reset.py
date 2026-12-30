# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Public reset contract and refusal of the removed clean-apply IPC method."""

import json
import sys

import pytest
from _control_support import git
from test_clean_preview import owner as preview_owner  # noqa: F401
from test_clean_preview import snapshot

from devlegate.ipc_protocol import IPCProtocolError, IPCRequest
from devlegate.ipc_server import dispatch_request


@pytest.fixture
def owner(request):
    return request.getfixturevalue("preview_owner")


def test_replaced_public_reset_ipc_and_cli_contract(owner, monkeypatch, capsys):
    import devlegate.cli as cli

    state = owner._runtime_store.observe()
    resources = snapshot(owner.execution_worktree_root / "work")
    refs = git(owner.repo, "show-ref").stdout
    remote = git(owner.repo, "ls-remote", "origin").stdout
    with pytest.raises(IPCProtocolError, match="unsupported method"):
        dispatch_request(owner, IPCRequest(
            1, "bad", "clean-apply", {"ticket_id": "T-1"},
        ))
    assert owner._runtime_store.observe() == state
    assert snapshot(owner.execution_worktree_root / "work") == resources
    assert git(owner.repo, "show-ref").stdout == refs
    assert git(owner.repo, "ls-remote", "origin").stdout == remote
    calls = []

    def request(_socket, method, payload, **kwargs):
        calls.append((method, payload, kwargs))
        return {"accepted": True, "status": "queued", "reason": None}

    monkeypatch.setattr(cli, "request", request)
    monkeypatch.setattr(sys, "argv", ["devlegate", "reset", "T-1", "--json"])
    assert cli.main() == 0
    [(method, payload, options)] = calls
    assert (method, payload) == ("reset", {"ticket_id": "T-1"})
    assert options["mutable"] is True
    request_id = options["request_id"]
    assert isinstance(request_id, str) and request_id
    output = capsys.readouterr()
    assert json.loads(output.out)["status"] == "queued"
    assert f"request {request_id} (reset ticket_id=T-1)" in output.err
    assert "transport ID is not the canonical domain identity" in output.err
