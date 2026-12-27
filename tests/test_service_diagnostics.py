# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
import dataclasses
import json

import pytest

from devlegate.cli import DevlegateError
from devlegate.runtime_locator import RuntimeLocator
from devlegate.service_diagnostics import (
    create,
    path_for,
    read,
    write,
)


@pytest.mark.parametrize("stage", ["startup", "runtime", "restart"])
def test_service_diagnostic_round_trip_replaces_atomically(tmp_path, stage):
    locator = RuntimeLocator(tmp_path, tmp_path / "state", "state-key")
    write(locator, create("startup", DevlegateError("previous failure")))
    diagnostic = create(stage, DevlegateError("terminal failure"))

    write(locator, diagnostic)
    target = path_for(locator)
    loaded, corrupt = read(locator)

    assert not corrupt
    assert loaded == diagnostic
    assert loaded.as_public_dict() == {
        "stage": stage,
        "exception_type": "DevlegateError",
        "message": "terminal failure",
        "occurred_at": diagnostic.occurred_at,
    }
    assert target.is_file()
    assert list(target.parent.glob("*.tmp")) == []


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("schema", "wrong"),
        ("stage", "unknown"),
        ("stage", None),
        ("stage", []),
        ("pid", True),
        ("pid", 0),
        ("pid", -1),
        ("pid", "123"),
        ("pid", 1.5),
        ("exception_type", 42),
        ("message", ""),
        ("occurred_at", None),
    ],
)
def test_service_diagnostic_rejects_invalid_fields(tmp_path, field, value):
    locator = RuntimeLocator(tmp_path, tmp_path / "state", "state-key")
    diagnostic = create("runtime", DevlegateError("failure"))
    if field != "schema":
        with pytest.raises(ValueError):
            dataclasses.replace(diagnostic, **{field: value})
    payload = diagnostic.as_dict() | {field: value}
    target = path_for(locator)
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(payload))

    assert read(locator) == (None, True)


@pytest.mark.parametrize("payload", ["not json", "[]", '{"schema":"wrong"}'])
def test_service_diagnostic_rejects_malformed_payload(tmp_path, payload):
    locator = RuntimeLocator(tmp_path, tmp_path / "state", "state-key")
    target = path_for(locator)
    target.parent.mkdir(parents=True)
    target.write_text(payload)

    assert read(locator) == (None, True)


def test_service_diagnostic_refuses_unknown_stage_before_write(tmp_path):
    locator = RuntimeLocator(tmp_path, tmp_path / "state", "state-key")
    with pytest.raises(ValueError, match="unknown service failure stage"):
        write(locator, create("unknown", DevlegateError("failure")))
    assert not locator.state_dir.exists()


@pytest.mark.parametrize("change", ["missing", "extra"])
def test_service_diagnostic_rejects_changed_v1_fields(tmp_path, change):
    locator = RuntimeLocator(tmp_path, tmp_path / "state", "state-key")
    payload = create("runtime", DevlegateError("failure")).as_dict()
    if change == "missing":
        del payload["message"]
    else:
        payload["extra"] = "unexpected"
    target = path_for(locator)
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(payload))
    assert read(locator) == (None, True)
