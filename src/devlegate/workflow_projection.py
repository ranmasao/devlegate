# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Disposable, owner-scoped observations of an explicit local control commit."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from collections import OrderedDict, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .change_explorer import observation_timeout
from .clean_preview import observe_git
from .git import GitObservationError
from .tickets import (
    WORKFLOW_STATES,
    Ticket,
    TicketContent,
    TicketError,
    TicketStore,
    bind_ticket_content,
    is_canonical_ticket_name,
    parse_ticket_content,
    ticket_graph_errors,
)

_OID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


@dataclass(frozen=True)
class WorkflowDirectory:
    state: str
    path: str
    mode: str | None
    object_id: str | None


@dataclass(frozen=True)
class CommittedWorkflowGraph:
    diagnostics: tuple[str, ...]
    store: TicketStore | None
    working_fingerprint: str

    @property
    def runnable(self) -> tuple[Ticket, ...]:
        return self.store.runnable if self.store is not None else ()

    def selected(self) -> Ticket | None:
        return self.store.selected() if self.store is not None else None


@dataclass(frozen=True)
class WorkflowProjection:
    control_head: str
    graph: CommittedWorkflowGraph


@dataclass(frozen=True)
class _ParsedBlob:
    content: TicketContent | None
    error: str | None
    digest: str


def _fingerprint(entries: list[str]) -> str:
    return hashlib.sha256("".join(entries).encode()).hexdigest()


def working_workflow_fingerprint(repo: Path, paths: Mapping[str, str]) -> str:
    """Read fresh canonical names, kinds and bytes, including ignored entries."""
    entries = []
    for state in WORKFLOW_STATES:
        observation_timeout()
        directory = repo / paths[state]
        if directory.is_symlink():
            entries.append(f"{state}\0symlink\n")
        elif directory.is_dir():
            entries.append(f"{state}\0dir\n")
            for path in sorted(directory.iterdir(), key=lambda item: item.name):
                if not is_canonical_ticket_name(path.name):
                    continue
                observation_timeout()
                if path.is_symlink():
                    kind, digest = "symlink", ""
                elif path.is_file():
                    kind, digest = "file", hashlib.sha256(path.read_bytes()).hexdigest()
                else:
                    kind, digest = "other", ""
                entries.append(f"{state}/{path.name}\0{kind}\0{digest}\n")
        else:
            kind = "non-directory" if directory.exists() else "missing"
            entries.append(f"{state}\0{kind}\n")
    return _fingerprint(entries)


def _remember(cache: OrderedDict, key, value, capacity: int) -> None:
    cache[key] = value
    cache.move_to_end(key)
    if len(cache) > capacity:
        cache.popitem(last=False)


class WorkflowProjectionCache:
    """Owner-scoped LRU for immutable scheduler projections of a project."""

    def __init__(
        self, repo: Path, workflow_paths: Mapping[str, str], *,
        graph_capacity: int = 4, blob_capacity: int = 2048,
    ) -> None:
        if set(workflow_paths) != set(WORKFLOW_STATES):
            raise TicketError("workflow paths must configure exactly all six states")
        paths = tuple((state, workflow_paths[state]) for state in WORKFLOW_STATES)
        for _, path in paths:
            if any(part in {"", ".", ".."} for part in path.split("/")) or "\0" in path:
                raise TicketError(f"not a canonical relative workflow path: {path!r}")
        if graph_capacity < 1 or blob_capacity < 1:
            raise ValueError("workflow cache capacities must be positive")
        self._repo = repo.absolute()
        self._paths = paths
        self._graph_capacity = graph_capacity
        self._blob_capacity = blob_capacity
        self._graphs: OrderedDict[
            tuple[WorkflowDirectory, ...], CommittedWorkflowGraph
        ] = OrderedDict()
        self._blobs: OrderedDict[str, _ParsedBlob] = OrderedDict()

    def observe(self, control_head: str) -> WorkflowProjection:
        """Materialize the full scheduler workflow at an exact commit."""
        if not _OID.fullmatch(control_head):
            raise GitObservationError("workflow requires a full control commit ID")
        if self._git(
            "rev-parse", "--verify", f"{control_head}^{{commit}}",
        ) != control_head.encode("ascii") + b"\n":
            raise GitObservationError(f"not an exact control commit: {control_head}")
        paths = tuple(dict.fromkeys(path for _, path in self._paths))
        tree = self._tree(control_head, *paths)
        directories = tuple(
            WorkflowDirectory(state, path, *tree.get(path, (None, None)))
            for state, path in self._paths
        )
        graph = self._graphs.get(directories)
        if graph is not None:
            self._graphs.move_to_end(directories)
        if graph is None:
            graph = self._build(directories)
            _remember(self._graphs, directories, graph, self._graph_capacity)
        return WorkflowProjection(control_head, graph)

    def ticket_from_blob(self, object_id: str, path: Path, state: str) -> Ticket:
        """Bind one exact immutable specification, independent of placement."""
        if not _OID.fullmatch(object_id):
            raise GitObservationError("ticket requires an exact blob identity")
        blob = self._blobs.get(object_id)
        if blob is None:
            blob = self._read_blobs([object_id])[object_id]
            _remember(self._blobs, object_id, blob, self._blob_capacity)
        if blob.error is not None:
            raise TicketError(f"invalid admitted ticket {path}: {blob.error}")
        return bind_ticket_content(path, state, blob.content)

    def _git(
        self, *args: str, input_text: str | None = None,
    ) -> bytes:
        try:
            return observe_git(
                self._repo, *args, input_text=input_text, binary=True,
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            detail = getattr(error, "stderr", None)
            reason = os.fsdecode(detail).strip() if detail else str(error)
            command = args[1] if args[0] == "--literal-pathspecs" else args[0]
            message = f"workflow Git {command} failed: {reason}"
            raise GitObservationError(message) from error

    def _tree(
        self, oid: str, *paths: str, recursive: bool = False,
    ) -> dict[str, tuple[str, str]]:
        raw = self._git(
            "--literal-pathspecs", "ls-tree", "--full-tree", "-zt",
            *(('-r',) if recursive else ()), oid, "--", *paths,
        )
        rows = raw.split(b"\0")
        entries = {}
        try:
            if rows.pop():
                raise ValueError("unterminated tree output")
            for row in rows:
                observation_timeout()
                info, path_bytes = row.split(b"\t", 1)
                mode, kind, obj = info.decode("ascii").split(" ")
                path = os.fsdecode(path_bytes)
                if (
                    not path or path in entries or not _OID.fullmatch(obj)
                    or len(obj) != len(oid) or (mode, kind) not in {
                        ("040000", "tree"), ("100644", "blob"), ("100755", "blob"),
                        ("120000", "blob"), ("160000", "commit"),
                    }
                ):
                    raise ValueError("invalid tree entry")
                entries[path] = mode, obj
        except ValueError as error:
            message = f"invalid workflow tree {oid}: {error}"
            raise GitObservationError(message) from error
        return entries

    def _read_blobs(self, oids: list[str]) -> dict[str, _ParsedBlob]:
        if not oids:
            return {}
        raw = self._git(
            "cat-file", "--batch", input_text="\n".join(oids) + "\n",
        )
        blobs = {}
        offset = 0
        for oid in oids:
            observation_timeout()
            end = raw.find(b"\n", offset)
            header = raw[offset:end].split(b" ") if end >= 0 else []
            expected = oid.encode("ascii")
            if header == [expected, b"missing"]:
                raise GitObservationError(f"workflow blob {oid} is unavailable")
            if (
                len(header) != 3 or header[:2] != [expected, b"blob"]
                or not header[2].isdigit() or len(header[2]) > len(str(len(raw)))
            ):
                raise GitObservationError(f"invalid batch response for blob {oid}")
            start = end + 1
            offset = start + int(header[2])
            payload = raw[start:offset]
            algorithm = "sha1" if len(oid) == 40 else "sha256"
            digest = hashlib.new(algorithm, usedforsecurity=False)
            digest.update(b"blob " + header[2] + b"\0")
            digest.update(payload)
            if raw[offset:offset + 1] != b"\n" or digest.hexdigest() != oid:
                raise GitObservationError(f"inconsistent workflow blob content: {oid}")
            offset += 1
            fingerprint = hashlib.sha256(payload).hexdigest()
            try:
                text = payload.decode("utf-8")
            except UnicodeDecodeError:
                blobs[oid] = _ParsedBlob(
                    None, "ticket text is not UTF-8", fingerprint,
                )
                continue
            try:
                content = parse_ticket_content(
                    text.replace("\r\n", "\n").replace("\r", "\n")
                )
            except TicketError as error:
                blobs[oid] = _ParsedBlob(None, str(error), fingerprint)
            else:
                blobs[oid] = _ParsedBlob(content, None, fingerprint)
        if offset != len(raw):
            raise GitObservationError("trailing data in workflow blob batch response")
        return blobs

    def _build(
        self, directories: tuple[WorkflowDirectory, ...],
    ) -> CommittedWorkflowGraph:
        listing = {}
        claims = []
        for directory in directories:
            if directory.mode != "040000" or directory.object_id is None:
                continue
            oid = directory.object_id
            if oid not in listing:
                listing[oid] = self._tree(oid, recursive=True)
            for name, (mode, obj) in sorted(listing[oid].items()):
                observation_timeout()
                if "/" not in name and is_canonical_ticket_name(name):
                    claims.append((directory, name, mode, obj))

        regular = {"100644", "100755"}
        oids = dict.fromkeys(obj for _, _, mode, obj in claims if mode in regular)
        blobs = {oid: self._blobs[oid] for oid in oids if oid in self._blobs}
        blobs.update(self._read_blobs(
            [oid for oid in oids if oid not in blobs],
        ))
        graph = self._assemble(directories, claims, blobs)
        observation_timeout()
        for oid in oids:
            _remember(self._blobs, oid, blobs[oid], self._blob_capacity)
        return graph

    def _assemble(
        self,
        directories: tuple[WorkflowDirectory, ...],
        claims: list[tuple[WorkflowDirectory, str, str, str]],
        blobs: Mapping[str, _ParsedBlob],
    ) -> CommittedWorkflowGraph:
        """Apply contextual and graph rules to already acquired workflow facts."""
        diagnostics = [
            f"managed workflow directory is unavailable: {directory.path}"
            for directory in directories
            if directory.mode != "040000" or directory.object_id is None
        ]
        regular = {"100644", "100755"}
        locations = defaultdict(list)
        tickets = []
        signatures: dict[str, list[str]] = defaultdict(list)
        for directory, name, mode, obj in claims:
            observation_timeout()
            relative = f"{directory.path}/{name}"
            path = self._repo / relative
            ticket_id = name[:-3]
            locations[ticket_id].append(path)
            ticket = diagnostic = None
            if mode not in regular:
                diagnostic = f"invalid managed ticket entry: {path}"
                kind, digest = ("symlink" if mode == "120000" else "other"), ""
            else:
                parsed = blobs[obj]
                kind, digest = "file", parsed.digest
                if parsed.content is None:
                    diagnostic = f"invalid ticket {path}: {parsed.error}"
                else:
                    try:
                        ticket = bind_ticket_content(
                            path, directory.state, parsed.content,
                        )
                    except TicketError as error:
                        diagnostic = str(error)
            signatures[directory.state].append(f"{directory.state}/{name}\0{kind}\0{digest}\n")
            if diagnostic is not None:
                diagnostics.append(diagnostic)
            if ticket is not None:
                tickets.append(ticket)
        graph_errors = tuple(ticket_graph_errors(tickets, locations))
        diagnostics.extend(map(str, graph_errors))
        working_entries = []
        for directory in directories:
            kind = {"040000": "dir", "120000": "symlink", None: "missing"}.get(
                directory.mode, "non-directory",
            )
            working_entries.append(f"{directory.state}\0{kind}\n")
            working_entries.extend(signatures[directory.state])
        store = None if diagnostics else TicketStore(
            tuple(sorted(tickets, key=lambda ticket: ticket.id))
        )
        return CommittedWorkflowGraph(
            tuple(diagnostics), store,
            _fingerprint(working_entries),
        )
