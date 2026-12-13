# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Create-only candidate Git effects against retained native owner intents.

This boundary neither forms checkpoints nor authorizes review or resource
disposal. The owner supplies those independent proofs and commits each scalar
boundary through its existing state-write lock and revision CAS.

ServiceEngine commits these boundaries through its state-write lock and revision
CAS. Local checkpoint/worker effects remain independently receipted.
"""

from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from devlegate.candidate_identity import Candidate, CandidateUpdate, ExecutionSource
from devlegate.git import (
    GitAncestryError,
    GitRunner,
    is_ancestor,
    push_refs,
    remote_ref,
)
from devlegate.runtime_store import RuntimeStoreError, SQLiteRuntimeStore


class CandidateError(RuntimeStoreError):
    """The exact candidate effect is unavailable, contradictory or unauthorized."""


def publication_address(endpoint: str) -> str:
    """Represent an admitted endpoint without publishing URL credentials.

    Authentication belongs to Git configuration. Refuse credential-bearing URL
    forms rather than guessing how to strip them into a usable review locator.
    SSH's ordinary login name (including scp syntax) is an address, not a secret.
    """
    parsed = urlsplit(endpoint)
    if (parsed.query or parsed.fragment or parsed.password is not None
            or (parsed.scheme in {"http", "https"} and parsed.username is not None)):
        raise CandidateError("admitted endpoint cannot be a credential-free locator")
    return endpoint


class CheckpointCandidate:
    def __init__(
        self, repo: Path, store: SQLiteRuntimeStore, *, runner: GitRunner,
        require_owner: Callable[[], None],
        commit: Callable[[CandidateUpdate | None, ExecutionSource | None], None],
    ) -> None:
        self.repo, self.store, self.runner = repo, store, runner
        self.require_owner, self.commit = require_owner, commit

    def _endpoint(self, execution_id: str) -> tuple[str, str]:
        resource = self.store.resource_for_execution(execution_id).authorization
        remote, endpoint = resource.remote_name, resource.remote_endpoint
        fetch = self.runner(
            self.repo, "remote", "get-url", "--all", remote, check=False,
        )
        push = self.runner(
            self.repo, "remote", "get-url", "--push", "--all", remote, check=False,
        )
        if (fetch.returncode or push.returncode
                or fetch.stdout.splitlines() != [endpoint]
                or push.stdout.splitlines() != [endpoint]):
            raise CandidateError("candidate fetch/push endpoint differs from admission")
        return remote, endpoint

    def _ref(self, ref: str) -> None:
        if self.runner(self.repo, "check-ref-format", ref, check=False).returncode:
            raise CandidateError("invalid candidate/source Git ref")

    def _observe(self, remote: str, ref: str) -> str | None:
        return remote_ref(self.repo, remote, ref, runner=self.runner)

    def _candidate(self, execution_id: str) -> Candidate:
        candidate = self.store.candidate(execution_id)
        if candidate is None:
            raise CandidateError("candidate intent is missing")
        return candidate

    def publish(
        self, execution_id: str, head: str, base: str, *,
        require_checkpoint: Callable[[], None],
        require_local_source: Callable[[], None],
    ) -> Candidate:
        """Publish H, or settle only a previously committed exact create intent.

        Checkpoint provenance remains mandatory on replay. Local reachability is
        necessary before a create, but not to acknowledge an independently
        available exact remote effect after a lost response/workspace removal.
        """
        self.require_owner()
        require_checkpoint()
        admission = self.store.find_execution(execution_id)
        if admission is None:
            raise CandidateError("candidate has no admitted execution")
        ref = f"refs/heads/devlegate/candidate/{admission.ticket_id}/{execution_id}"
        self._ref(ref)
        remote, _endpoint = self._endpoint(execution_id)
        expected_source = ExecutionSource(execution_id, head, base, execution_id)
        candidate = self.store.candidate(execution_id)
        source = self.store.execution_source(execution_id)
        observed = self._observe(remote, ref)
        if candidate is None:
            if source is not None:
                raise CandidateError("execution already has another reviewable source")
            if observed is not None:
                raise CandidateError(
                    "pre-intent candidate ref is occupied; cannot adopt",
                )
            require_local_source()
            self.commit(
                CandidateUpdate(execution_id, "create", checkpoint=head, ref=ref),
                expected_source,
            )
            candidate = self._candidate(execution_id)
        elif (candidate.checkpoint != head or candidate.ref != ref
              or source != expected_source):
            raise CandidateError("candidate/source identity differs from checkpoint")
        if candidate.retirement_kind is not None:
            raise CandidateError("retired candidate cannot be recreated or published")
        if candidate.confirmed:
            if observed != head:
                raise CandidateError("confirmed candidate disappeared or was replaced")
            return candidate
        if observed not in {None, head}:
            raise CandidateError("pending candidate ref is foreign; intent retained")
        if observed is None:
            self.require_owner()
            latest = self.store.open_cycle(admission.ticket_id)
            if latest is None or latest.execution_id != execution_id:
                raise CandidateError(
                    "candidate create requires the current open execution",
                )
            require_checkpoint()
            require_local_source()
            result = push_refs(
                self.repo, remote, f"{head}:{ref}",
                options=(f"--force-with-lease={ref}:",), runner=self.runner,
            )
            observed = self._observe(remote, ref)
            if observed != head:
                raise CandidateError(
                    result.stderr.strip() or "candidate create result is unproved",
                )
        self.commit(CandidateUpdate(execution_id, "confirm"), None)
        return self._candidate(execution_id)

    def require_available(self, creating_execution: str) -> Candidate:
        self.require_owner()
        candidate = self._candidate(creating_execution)
        if not candidate.confirmed or candidate.retirement_kind is not None:
            raise CandidateError("candidate is not confirmed and retained")
        remote, _endpoint = self._endpoint(creating_execution)
        if self._observe(remote, candidate.ref) != candidate.checkpoint:
            raise CandidateError("confirmed candidate disappeared or was replaced")
        return candidate

    def reuse(
        self, execution_id: str, creating_execution: str, head: str, base: str, *,
        validation_execution: str, require_validation: Callable[[], None],
        require_checkpoint: Callable[[], None],
    ) -> ExecutionSource:
        """Bind a distinct execution; equal SHA alone never supplies validation."""
        self.require_owner()
        require_checkpoint()
        require_validation()
        self._endpoint(execution_id)
        candidate = self.require_available(creating_execution)
        if candidate.checkpoint != head:
            raise CandidateError("reused candidate checkpoint differs")
        source = ExecutionSource(
            execution_id, head, base, creating_execution,
            validation_execution=validation_execution,
        )
        existing = self.store.execution_source(execution_id)
        if existing is None:
            self.commit(None, source)
        elif existing != source:
            raise CandidateError("execution already has another reviewable source")
        return source

    def product_source(
        self, execution_id: str, head: str, base: str, product_ref: str, *,
        require_validation: Callable[[], None], require_checkpoint: Callable[[], None],
    ) -> ExecutionSource:
        """Record actual canonical reachability when validation policy permits it."""
        self.require_owner()
        require_checkpoint()
        require_validation()
        tip = self.require_product(execution_id, head, base, product_ref)
        existing = self.store.execution_source(execution_id)
        if existing is not None:
            if (existing.candidate_execution is not None
                    or existing.checkpoint != head or existing.effective_base != base
                    or existing.product_ref != product_ref):
                raise CandidateError("execution already has another reviewable source")
            # Retain the admitted observation; do not rewrite it with today's tip.
            return existing
        source = ExecutionSource(
            execution_id, head, base, product_ref=product_ref, product_tip=tip,
        )
        self.commit(None, source)
        return source

    def product_tip(self, execution_id: str, product_ref: str) -> str | None:
        """Observe the configured product at the exact admitted Git endpoint."""
        self._ref(product_ref)
        if not product_ref.startswith("refs/heads/") or product_ref.startswith(
            "refs/heads/devlegate/",
        ):
            raise CandidateError("product source is not an ordinary product branch")
        remote, _endpoint = self._endpoint(execution_id)
        return self._observe(remote, product_ref)

    def require_product(
        self, execution_id: str, head: str, base: str, product_ref: str,
    ) -> str:
        """Prove current exact A/H reachability, without replacement objects."""
        self.require_owner()
        tip = self.product_tip(execution_id, product_ref)
        if tip is None:
            raise CandidateError("canonical product source is absent")
        for ancestor, descendant in {(base, head), (base, tip), (head, tip)}:
            try:
                contains = ancestor == descendant or is_ancestor(
                    self.repo, ancestor, descendant, runner=self._history,
                )
            except GitAncestryError as error:
                raise CandidateError("canonical product ancestry is UNKNOWN") from error
            if not contains:
                raise CandidateError("canonical product does not contain exact A/H")
        return tip

    def _history(self, repo: Path, *args: str, **kwargs):
        return self.runner(repo, "--no-replace-objects", *args, **kwargs)

    def require_disposable(self, creating_execution: str) -> Candidate:
        """Observe contradictions before an operation discards its local source.

        This grants no deletion authority. Pending creates may be absent or have
        an exact lost result; confirmed creations may only be absent following
        committed retirement authorization.
        """
        self.require_owner()
        candidate = self._candidate(creating_execution)
        remote, _endpoint = self._endpoint(creating_execution)
        observed = self._observe(remote, candidate.ref)
        if (observed not in {None, candidate.checkpoint}
                or candidate.absent and observed is not None
                or candidate.retirement_kind is not None and not candidate.confirmed
                and observed is not None
                or candidate.confirmed and observed is None
                and candidate.retirement_kind is None):
            raise CandidateError("candidate changed before resource disposal")
        return candidate

    def retire(
        self, creating_execution: str, *, kind: str, control: str,
        require_consumers_finished: Callable[[], None],
    ) -> Candidate:
        """Persist authorization, delete with an H lease, then settle exact absence."""
        self.require_owner()
        candidate = self._candidate(creating_execution)
        remote, _endpoint = self._endpoint(creating_execution)
        observed = self._observe(remote, candidate.ref)
        if candidate.retirement_kind is not None and (
            candidate.retirement_kind, candidate.retirement_control
        ) != (kind, control):
            raise CandidateError("candidate retirement authorization differs")
        if candidate.absent:
            if observed is not None:
                raise CandidateError("released candidate ref has a later occupant")
            return candidate
        if candidate.retirement_kind is None:
            if observed not in {None, candidate.checkpoint} or (
                candidate.confirmed and observed is None
            ):
                raise CandidateError(
                    "candidate changed before retirement authorization",
                )
            require_consumers_finished()
            # A committed create intent may have no effect, or a lost create
            # result. Resolve it without ever creating on a closed execution.
            # Confirm an observed exact result before authorizing its deletion;
            # absence instead retires an unexecuted intent as such.
            if not candidate.confirmed and observed == candidate.checkpoint:
                self.commit(CandidateUpdate(creating_execution, "confirm"), None)
            self.commit(CandidateUpdate(
                creating_execution, "authorize-retirement", retirement_kind=kind,
                retirement_control=control,
            ), None)
            candidate = self._candidate(creating_execution)
            observed = self._observe(remote, candidate.ref)
        if (candidate.retirement_kind, candidate.retirement_control) != (kind, control):
            raise CandidateError("candidate retirement authorization was not committed")
        if not candidate.confirmed and observed is not None:
            raise CandidateError("unexecuted candidate retirement ref became occupied")
        if observed not in {None, candidate.checkpoint}:
            raise CandidateError("candidate retirement found a foreign ref")
        if observed is not None:
            self.require_owner()
            require_consumers_finished()
            result = push_refs(
                self.repo, remote, f":{candidate.ref}",
                options=(f"--force-with-lease={candidate.ref}:{candidate.checkpoint}",),
                runner=self.runner,
            )
            if self._observe(remote, candidate.ref) is not None:
                raise CandidateError(
                    result.stderr.strip() or "candidate deletion unproved",
                )
        self.commit(CandidateUpdate(creating_execution, "settle-absence"), None)
        return self._candidate(creating_execution)
