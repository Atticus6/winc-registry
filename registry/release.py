"""Verify, publish or restore a static catalog. 核验、发布或恢复静态目录。"""

import fcntl
import json
import os
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from semver import Version

from . import ROOT
from .catalog import artifact, encode, sha, verify


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Unexpected link — {path}")
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"Immutable file differs — {path}")
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
            name.chmod(0o644)
            os.replace(name, path)
        finally:
            name.unlink(missing_ok=True)


def check_versions(latest, proposed, restored, registrations=None):
    for item in proposed:
        plugin = item["id"]
        old = latest.get(plugin)
        if old is None:
            continue
        source, prior = item["source"], old["source"]
        version, previous = Version.parse(item["version"]), Version.parse(old["version"])
        if old.get("status") == "blocked" and source["commit"] == prior["commit"]:
            raise ValueError(f"{plugin} — A blocked release cannot be restored")
        registration = (registrations or {}).get(plugin, {})
        identity_changed = any(source[k] != prior[k] for k in ("ownerId", "repositoryId", "official"))
        if "transfer" in registration and not identity_changed:
            raise ValueError(f"{plugin} — Transfer metadata requires an identity change")
        if identity_changed:
            validate_transfer(plugin, source, prior, registration)
            if version <= previous:
                raise ValueError(f"{plugin} — Transfer requires a newer version")
        if version < previous:
            raise ValueError(f"{plugin} — Downgrade blocked")
        if version == previous:
            unchanged_move = (
                item["version"] == old["version"]
                and source["path"] != prior["path"]
                and item["download"]["filesSha256"] == old["download"]["filesSha256"]
            )
            unchanged_rename = (
                item["version"] == old["version"]
                and all(source[k] == prior[k] for k in source if k != "url")
                and item["download"]["type"] == old["download"]["type"]
                and item["download"]["filesSha256"] == old["download"]["filesSha256"]
            )
            if not (unchanged_move or unchanged_rename) and any(
                item[k] != old[k] for k in ("version", "source", "download")
            ):
                raise ValueError(f"{plugin} — Version already used")
        if old.get("removed") and plugin not in restored:
            raise ValueError(f"{plugin} — Confirm restoration with --restore")


def check_withdrawn(latest, withdrawn):
    for item in withdrawn:
        plugin = item["id"]
        old = latest.get(plugin)
        if old is None:
            raise ValueError(f"{plugin} — Cannot withdraw an unpublished ID")
        if any(item[key] != old[key] for key in ("version", "source", "download")):
            raise ValueError(f"{plugin} — Withdrawal must retain the published pin")
        prior = old.get("status", "active")
        if prior == "blocked" and item["status"] != "blocked":
            raise ValueError(f"{plugin} — A blocked release cannot be downgraded")
        blocked = set(item.get("blockedCommits", []))
        if not set(old.get("blockedCommits", [])).issubset(blocked):
            raise ValueError(f"{plugin} — Keep revoked SHAs")
        if item["source"]["commit"] in blocked and item["status"] != "blocked":
            raise ValueError(f"{plugin} — A revoked pin must remain blocked")


def published():
    path = ROOT / "index.json"
    if not path.is_file():
        return {}
    index = json.loads(path.read_bytes())
    return {item["id"]: item for item in index["plugins"] + index.get("withdrawn", [])}


def validate_transfer(plugin, source, prior, reg):
    transfer = reg.get("transfer", {})
    if (
        prior["official"]
        or source["official"]
        or str(transfer.get("from_owner_id")) != prior["ownerId"]
        or str(transfer.get("from_repository_id")) != prior["repositoryId"]
        or not reg.get("review")
    ):
        raise ValueError(f"{plugin} — Transfer requires evidence and previous IDs")


def activate(root, digest, source=None, *, restored=(), reason):
    """Commit the snapshot, high-water marks and audit record with one pointer switch."""
    if not reason.strip():
        raise ValueError("Supply a review reference or reason")
    public = root / "public"
    public.mkdir(parents=True, exist_ok=True)
    if public.is_symlink() or (root / "history").is_symlink():
        raise ValueError("Unexpected release directory link")
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pointer = public / "index.json"
        state = {"latest": {}, "snapshots": [], "snapshot": None}
        if pointer.is_symlink():
            record = pointer.resolve(strict=True)
            if record.parent.parent != (root / "history").resolve() or record.name != "index.json":
                raise ValueError("Unexpected index target")
            state = json.loads((record.parent / "registry.release.json").read_bytes())
            if sha(record.read_bytes()) != state["snapshot"]:
                raise ValueError("Active index differs from release history")
        elif pointer.exists() or any((root / "history").glob("*/registry.release.json")):
            raise ValueError("Missing or unmanaged index")

        latest = state["latest"]
        snapshots = state["snapshots"]
        if source is None:
            if digest not in snapshots:
                raise ValueError("Only previously published snapshots can be restored")
            _, index = verify(public, digest, historical=True)
        else:
            _, index = verify(source, digest)
            check_withdrawn(latest, index.get("withdrawn", []))
            records = {
                item["id"]: tomllib.loads(
                    json.loads(artifact(source, "details", item["detailSha256"]))["registration"]
                )
                for item in index["plugins"]
            }
            check_versions(latest, index["plugins"], restored, records)
            for item in index["plugins"]:
                detail = item["detailSha256"]
                write_atomic(public / "details" / (detail + ".json"), artifact(source, "details", detail))
            raw = artifact(source, "snapshots", digest)
            write_atomic(public / "snapshots" / (digest + ".json"), raw)
            verify(public, digest, historical=True)
            for old in latest.values():
                old["removed"] = True
            for item in index["plugins"]:
                latest[item["id"]] = {
                    **{k: item[k] for k in ("version", "source", "download")},
                    "status": item.get("status", "active"),
                    "blockedCommits": item.get("blockedCommits", []),
                    "removed": False,
                }
            for item in index.get("withdrawn", []):
                latest[item["id"]] = {
                    **{k: item[k] for k in ("version", "source", "download")},
                    "status": item["status"],
                    "blockedCommits": item.get("blockedCommits", []),
                    "removed": True,
                }
            if digest not in snapshots:
                snapshots.append(digest)
        if state["snapshot"] == digest:
            return
        event = {
            "action": "rollback" if source is None else "publish",
            "at": datetime.now(UTC).isoformat(),
            "reason": reason,
            "previous": state["snapshot"],
            "snapshot": digest,
            "registryCommit": index["registryCommit"],
            "tool": index["tool"],
            "latest": latest,
            "snapshots": snapshots,
        }
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp)
            write_atomic(stage / "index.json", artifact(public, "snapshots", digest))
            write_atomic(stage / "registry.release.json", encode(event))
            stage.chmod(0o755)
            dest = root / "history" / event["at"]
            dest.parent.mkdir(exist_ok=True)
            stage.rename(dest)
            link = dest / "next"
            try:
                link.symlink_to(os.path.relpath(dest / "index.json", public))
                os.replace(link, pointer)
            except OSError:
                link.unlink(missing_ok=True)
                dest.rename(stage)
                raise
