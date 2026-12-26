# Copyright (c) 2026 Daniil Romanov
# Licensed under the EUPL-1.2.
# SPDX-License-Identifier: EUPL-1.2
"""Identity-bound authorization and WAL-ordered exact resource retirement."""

import os
import stat
from pathlib import Path

from devlegate.clean_preview import observe_git
from devlegate.git import remote_ref, resolve_ref_commit
from devlegate.resource_binding import _safe_path
from devlegate.workspace_application import (
    dependency_administrations,
)


def _submodule_names(repo, paths):
    """Map Gitlinks to unique, safe names from the committed configuration."""
    if not paths:
        return {}
    output = observe_git(
        repo, "config", "--blob", "HEAD:.gitmodules", "--null",
        "--get-regexp", r"^submodule\..*\.path$",
    ).stdout
    mapping = {}
    names = set()
    for entry in output.split("\0"):
        if not entry:
            continue
        key, separator, value = entry.partition("\n")
        if (not separator or not key.startswith("submodule.")
                or not key.endswith(".path")):
            raise ValueError("reset submodule configuration is malformed")
        name = key[len("submodule."):-len(".path")]
        if (not name or "\\" in name or any(
            component in {"", ".", ".."} for component in name.split("/")
        )):
            raise ValueError("reset submodule name is unsafe")
        if name in names or value in mapping:
            raise ValueError("reset submodule configuration is ambiguous")
        names.add(name)
        mapping[value] = name
    if any(str(path) not in mapping for path in paths):
        raise ValueError("reset submodule name is absent")
    return mapping


def _require_discardable_generation(binding, *, application_attempt=None):
    """Bound dirty discard to this checkout and its proved module admin tree.

    Do not follow content symlinks. Unknown repositories, special files, mount
    boundaries and Git admin locks are uncertainties, not ordinary source edits.
    """
    manager = binding.manager
    workspace = binding.observe_disposition(application_attempt=application_attempt)
    admin = binding._validate_local_identity()
    allowed_gitfiles = {manager.path / ".git"}
    dependencies = {}
    administrations = {}
    if application_attempt is not None:
        store = binding.store(manager)
        pending = store.pending_application(binding.intent["generation"])
        if pending is None or pending.attempt != application_attempt:
            raise ValueError("reset dependency application changed")
        facts = store.installation_application(application_attempt).dependencies
        dependencies = {fact.path: fact for fact in facts}
        administrations = dependency_administrations(
            manager.path, admin, pending.checkpoint, facts, runner=observe_git,
            target=pending.candidate,
        )

    def modules(repo, parent_admin):
        manager._validate_submodule_paths(repo)
        prefix = str(repo.relative_to(manager.path))
        prefix = "" if prefix == "." else prefix + "/"
        direct = {relative.removeprefix(prefix) for relative in dependencies
                  if relative.startswith(prefix) and not any(
                      relative.startswith(other + "/") for other in dependencies
                      if other != relative and other.startswith(prefix))}
        paths = set(manager._gitlink_paths(repo)) | {Path(name) for name in direct}
        names = _submodule_names(repo, [p for p in paths if str(p) not in direct])
        for relative in paths:
            path = repo / relative
            gitfile = path / ".git"
            _safe_path(gitfile)
            relative_path = str(path.relative_to(manager.path))
            fact = dependencies.get(relative_path)
            if (fact is not None and not gitfile.exists()
                    and fact.effect in {"remove", "add"}):
                # observe_disposition already proved the exact empty/relocated
                # native slot and its admitted administrative relationship.
                continue
            if not gitfile.is_file():
                raise ValueError("reset submodule has unproved Git administration")
            target = Path(observe_git(
                path, "rev-parse", "--absolute-git-dir",
            ).stdout.strip())
            _safe_path(target)
            expected = (administrations[relative_path] if fact is not None else
                        parent_admin / "modules" / names[str(relative)])
            if target != expected:
                raise ValueError("reset submodule Git directory is outside generation")
            allowed_gitfiles.add(gitfile)
            modules(path, target)

    modules(manager.path, admin)

    def scan(root, *, administration=False):
        device = root.stat().st_dev

        def unavailable(error):
            raise error

        for directory, dirs, files in os.walk(
            root, followlinks=False, onerror=unavailable,
        ):
            if not administration and (
                "HEAD" in files and "objects" in dirs and "refs" in dirs
            ):
                # A bare repository has no .git entry. Treat its recognizable
                # administration as foreign evidence too, without opening it or
                # running Git in an unproved repository.
                raise ValueError(
                    "reset generation contains an unproved bare repository"
                )
            for name in [*dirs, *files]:
                path = Path(directory) / name
                mode = path.lstat()
                if name == ".git" and path not in allowed_gitfiles:
                    raise ValueError("reset generation contains an unproved repository")
                if stat.S_ISLNK(mode.st_mode):
                    if administration:
                        raise ValueError("reset Git administration contains a symlink")
                    continue  # Git unlinks content symlinks; never follows them.
                if mode.st_dev != device or path.is_mount():
                    raise ValueError("reset generation contains a mount boundary")
                if not (stat.S_ISREG(mode.st_mode) or stat.S_ISDIR(mode.st_mode)):
                    raise ValueError("reset generation contains a special file")
                if administration and name.endswith(".lock"):
                    raise ValueError("reset Git administration is locked")

    scan(manager.path)
    scan(admin, administration=True)
    return workspace


def _apply_retirement_effect(
    owner, binding, operation, expected=None, *, discard_dirty=False,
):
    """The shared exact Git effects, reached only after a caller's WAL gate."""
    if operation == "worktree":
        manager = binding.manager
        # Git needs one force for initialized, recursively proved submodules.
        # Never override a lock, double-force, prune, or remove an unknown path.
        submodules = manager._gitlink_paths(manager.path)
        observe_git(
            owner.repo, "worktree", "remove",
            *(("--force",) if submodules or discard_dirty else ()),
            "--", str(manager.path),
        )
    elif operation == "local":
        observe_git(owner.repo, "update-ref", "--no-deref", "-d",
                    str(binding.intent["ref"]), expected)
    else:
        raise ValueError("unknown exact retirement effect")


def retire_ticket_generation(owner, binding):
    """Use the same staged WAL and exact-ref leases for an internal ticket reset.

    This entry point receives an owner-derived immutable binding, not operator
    confirmation. It never infers authority from a matching branch name or SHA.
    """
    from devlegate.ticket_reset import _save, require_control

    while True:
        owner._assert_repository_owner()
        require_control(owner, binding)
        intent = owner._state["ticket_reset"]
        if intent["cycle_execution_id"] is not None:
            owner._require_cycle_candidate_disposal(intent["cycle_execution_id"])
        journal = intent["retirement"]
        binding._validate_intent()
        if remote_ref(
            owner.repo, str(binding.intent["remote"]),
            f"refs/heads/{binding.manager.branch}", runner=observe_git,
        ) is not None:
            raise ValueError(
                "foreign remote work branch appeared after reset admission",
            )
        if journal.get("status") == "completed" and binding.custody()[0] == "released":
            return
        binding.require_current(retiring=True)
        binding.retire_custody()
        # RESET is an explicit discard of the observed native cut, not settlement
        # of an uncertain commit or permission to invoke its hooks again.
        binding._require_worker_known()
        pending = None
        if intent["installation_attempt"] is not None:
            pending = binding.store(binding.manager).pending_application(
                binding.intent["generation"],
            )
            if (pending is None
                    or pending.attempt != intent["installation_attempt"]
                    or pending.source_execution != binding.intent["execution_id"]):
                raise ValueError("reset application slot changed before retirement")
        if binding.is_unlaunched_transfer():
            # The journal samples physical occupancy (possibly C), while launch
            # absence belongs to the source's immutable installed checkpoint H.
            # Keep these independent even after worktree/ref retirement ACK loss.
            binding.require_unlaunched_install(
                pending.checkpoint if pending is not None else binding._expected_head(),
            )
        elif binding.is_unlaunched_handoff():
            binding.require_unlaunched_handoff(
                journal.get("head") or binding._expected_head(),
            )
        else:
            binding.require_worker_retirement()
        manager = binding.manager
        if not journal:
            workspace = _require_discardable_generation(
                binding, application_attempt=intent["installation_attempt"],
            )
            reconciliation = owner._state.get("reconciliation")
            if (intent["installation_attempt"] is None
                    and reconciliation is not None) and (
                (reconciliation.get("resumed_execution_id")
                 if reconciliation["status"] == "resolved"
                 else reconciliation["execution_id"]) != binding.intent["execution_id"]
                or reconciliation["worker_checkpoint"] != workspace.head
            ):
                raise ValueError(
                    "active reconciliation source changed after reset admission"
                )
            journal = {"status": "worktree-pending", "head": workspace.head,
                       "registration": manager._registrations()[manager.path.resolve()]}
            _save(owner, intent, retirement=journal)
            continue
        if journal["status"] == "completed":
            binding.retire_custody(settled=True)
            return
        registrations = manager._registrations()
        _safe_path(manager.path)
        absent = not manager.path.exists() and not any(
            p == manager.path.resolve() or r.get("branch") == manager.branch
            for p, r in registrations.items()
        )
        local = resolve_ref_commit(
            owner.repo, str(binding.intent["ref"]), runner=observe_git,
        )
        symbolic = observe_git(owner.repo, "symbolic-ref", "--quiet",
                               str(binding.intent["ref"]), check=False)
        if symbolic.returncode != 1:
            raise ValueError("reset local ref is symbolic or unavailable")
        stage = journal["status"]
        if local != journal["head"] and not (
            local is None and stage == "local-pending"
        ):
            raise ValueError("reset local ref changed")
        if stage == "worktree-pending":
            pins = [(binding, binding.intent["execution_id"], journal["head"])]
            if pending is not None:
                store = binding.store(manager)
                from devlegate.resource_binding import ResourceBinding

                target = ResourceBinding.from_subject(
                    manager, store.resource_for_operation(pending.attempt),
                )
                pins = [(binding, pending.source_execution, pending.checkpoint),
                        (target, pending.execution_id, pending.candidate)]
            for subject, execution, head in pins:
                owner._receipt_code_pin(
                    subject,
                    f"refs/devlegate/executions/{intent['ticket_id']}/{execution}",
                    head, retiring=True,
                )
            if not absent:
                workspace = _require_discardable_generation(
                    binding, application_attempt=intent["installation_attempt"],
                )
                if workspace.head != journal["head"] or registrations.get(
                    manager.path.resolve()
                ) != journal["registration"]:
                    raise ValueError("reset worktree identity changed")
                _apply_retirement_effect(owner, binding, "worktree", discard_dirty=True)
                continue
            following = "local-pending"
        elif not absent:
            raise ValueError("reset retired worktree reappeared")
        elif stage == "local-pending":
            if local is not None:
                _apply_retirement_effect(owner, binding, "local", local)
                continue
            # The exact reset journal now proves disposal of both live roots.
            # Formation remains held evidence, never a successful checkpoint.
            formation = binding.store(manager).formation(binding.intent["execution_id"])
            if formation is not None:
                from devlegate.checkpoint_formation import _release_installation_start

                _release_installation_start(binding, formation)
            following = "completed"
        else:
            raise ValueError("invalid reset retirement journal")
        _save(owner, intent, retirement={**journal, "status": following},
              release_resources=((binding.intent["generation"],)
                                 if following == "completed" else ()),
               cancel_resources=())
