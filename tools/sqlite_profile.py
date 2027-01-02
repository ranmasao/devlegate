# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Opt-in pytest SQLite operation diagnostics; see docs/owner-connections.md."""

import collections
import functools
import inspect
import json
import sqlite3
from contextlib import nullcontext

import pytest


def pytest_addoption(parser):
    parser.addoption("--sqlite-profile-no-sessions", action="store_true",
                     help="negative control: disable owner connection retention")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    from devlegate.runtime_store import SQLiteRuntimeStore

    counts = collections.Counter()
    boundaries = collections.Counter()
    connect = sqlite3.connect
    validate = SQLiteRuntimeStore._validate_schema
    session = SQLiteRuntimeStore.owner_session
    item._sqlite_profile_restore = (connect, validate, session)

    def trace(sql):
        verb = sql.lstrip().split()[0].upper()
        if verb in {"SELECT", "COMMIT", "BEGIN", "ROLLBACK"}:
            counts[verb] += 1

    @functools.wraps(connect)
    def measured_connect(*args, **kwargs):
        result = connect(*args, **kwargs)
        counts["opens"] += 1
        frame = inspect.currentframe().f_back
        if frame.f_code.co_name == "_connect":
            store = frame.f_locals["self"]
            frame = frame.f_back
            retained = getattr(store._owner_local, "session", None) is not None
            if frame.f_code.co_name == "_acquire":
                frame = frame.f_back
            boundary = ("owner:" if retained else "independent:") + frame.f_code.co_name
        else:
            boundary = "other:" + frame.f_code.co_name
        boundaries[boundary] += 1
        result.set_trace_callback(trace)
        return result

    def measured_validate(connection):
        counts["validations"] += 1
        return validate(connection)

    sqlite3.connect = measured_connect
    SQLiteRuntimeStore._validate_schema = staticmethod(measured_validate)
    if item.config.getoption("--sqlite-profile-no-sessions"):
        SQLiteRuntimeStore.owner_session = lambda _self: nullcontext()
    try:
        yield
    finally:
        print("SQLITE_DIAGNOSTIC", item.nodeid, json.dumps({
            "operations": dict(counts), "open_boundaries": dict(boundaries),
        }, sort_keys=True))


@pytest.hookimpl(hookwrapper=True, tryfirst=True)
def pytest_runtest_teardown(item):
    try:
        yield
    finally:
        if restore := getattr(item, "_sqlite_profile_restore", None):
            from devlegate.runtime_store import SQLiteRuntimeStore

            connect, validate, session = restore
            sqlite3.connect = connect
            SQLiteRuntimeStore._validate_schema = staticmethod(validate)
            SQLiteRuntimeStore.owner_session = session
