"""Build and verify the portable catalog without running plugin commands."""

import hashlib
import io
import json
import re
import stat
import tomllib
import zipfile
from datetime import datetime
from pathlib import PurePosixPath

from . import PLUGIN_ID, REPOSITORY, VALIDATOR, valid_identity, valid_source_path
from .manifest import parse_manifest, validate_manifest

REPOSITORY_ID = 1486748215
OWNER_ID = 282221413
URL = "https://github.com/" + REPOSITORY
SHA256 = re.compile(r"[0-9a-f]{64}")
COMMIT_SHA = re.compile(r"[0-9a-f]{40}")


def encode(data):
    return (json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def validate_files(files):
    if not files or len(files) > 10000:
        raise ValueError("Invalid file count")
    for name in files:
        if not isinstance(name, str):
            raise TypeError("Invalid file path")
        path = PurePosixPath(name)
        if (
            not path.parts
            or path.is_absolute()
            or ".." in path.parts
            or str(path) != name
            or "\\" in name
            or ":" in name
        ):
            raise ValueError(f"Invalid file path — {name!r}")


def verify_archive(data, item, detail):
    """Verify the complete registered directory in a GitHub source archive."""
    record = json.loads(detail)
    if sha(detail) != item["detailSha256"] or sha(encode(record["files"])) != item["download"]["filesSha256"]:
        raise ValueError("Invalid source metadata")
    path = item["source"]["path"]
    archive_root = f"{item['source']['url'].rsplit('/', 1)[-1]}-{item['source']['commit']}/"
    root = archive_root + path + "/"
    found = {}
    total = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            name = entry.filename
            if not name.startswith(root) or entry.is_dir():
                continue
            relative = name[len(root) :]
            validate_files({relative: None})
            if relative in found or stat.S_IFMT(entry.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError(f"Invalid archive entry — {name}")
            total += entry.file_size
            if entry.file_size > 64 * 1024 * 1024 or total > 256 * 1024 * 1024 or len(found) >= 10000:
                raise ValueError("Archive exceeds size limit")
            found[relative] = sha(archive.read(entry))
    if found != record["files"]:
        raise ValueError("The source archive differs from the registered files")
    return len(found)


def localize(value, tables):
    if tables and value.startswith("%") and value.endswith("%"):
        key = value[1:-1]
        return {lang: table.get(key, value) for lang, table in tables.items()}
    return {"en-US": value}


def validate_references(manifest, files, locales):
    for locale, table in locales.items():
        if not isinstance(table, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in table.items()
        ):
            raise ValueError(f"Invalid locale table — {locale}")

    contributes = manifest.get("contributes", {})
    paths = []
    for kind in ("themes", "grammarFragments"):
        paths.extend(contributes.get(kind, []))
    paths.extend(item["path"] for item in contributes.get("snippets", []))
    paths.extend(
        item["icon"]
        for item in contributes.get("buttons", [])
        if "icon" in item and not item["icon"].startswith("winc:")
    )
    for path in paths:
        validate_files({path: None})
        if path not in files:
            raise ValueError(f"Missing referenced file — {path}")
    for item in contributes.get("localizations", []):
        path = item["path"]
        validate_files({path: None})
        if path not in files and not any(
            str(PurePosixPath(name).parent) == path and name.lower().endswith(".ftl") for name in files
        ):
            raise ValueError(f"Missing language files — {path}")


def policy(reg):
    result = {"status": reg.get("status", "active")}
    if "replacement" in reg:
        result["replacement"] = reg["replacement"]
    if "blocked_commits" in reg:
        result["blockedCommits"] = sorted(reg["blocked_commits"])
    return result


def validate_blocked_commits(item):
    blocked = item.get("blockedCommits", [])
    if not isinstance(blocked, list) or any(
        not isinstance(commit, str) or not COMMIT_SHA.fullmatch(commit) for commit in blocked
    ):
        raise ValueError("Invalid blocked commit list")
    if blocked != sorted(set(blocked)):
        raise ValueError("Blocked commits must be unique and sorted by SHA")
    return blocked


def describe(registration, files, committed_at):
    """Derive both records from the exact bytes available to installers."""
    reg = tomllib.loads(registration)
    if not VALIDATOR.is_valid(reg) or not valid_source_path(reg["path"]):
        raise ValueError("Invalid embedded registration")
    validate_files(files)
    manifest = parse_manifest(files["plugin.json"])
    validate_manifest(manifest)
    if (
        manifest["version"] != reg["version"]
        or not PLUGIN_ID.fullmatch(manifest["id"])
        or not valid_identity(manifest["id"], reg)
    ):
        raise ValueError("Invalid package manifest")
    kind = manifest["type"]
    if datetime.fromisoformat(committed_at).tzinfo is None:
        raise ValueError("Missing commit timezone")
    official = reg["repository"] == REPOSITORY
    source = {
        "ownerId": str(OWNER_ID if official else reg["owner_id"]),
        "repositoryId": str(REPOSITORY_ID if official else reg["repository_id"]),
        "url": "https://github.com/" + reg["repository"],
        "official": official,
        "commit": reg["commit"],
        "committedAt": committed_at,
        "path": reg["path"],
    }
    locales = {
        PurePosixPath(name).stem: parse_manifest(content)
        for name, content in files.items()
        if PurePosixPath(name).parent == PurePosixPath("locales") and name.endswith(".json")
    }
    license_data = files.get("LICENSE")
    if not license_data or len(license_data) > 1024 * 1024:
        raise ValueError("Missing or oversized plugin LICENSE")
    validate_references(manifest, files, locales)
    overview = files.get("README.md")
    if not overview or len(overview) > 1024 * 1024:
        raise ValueError("Missing or oversized README.md")
    readmes = {"default": overview.decode("utf-8")}
    for name, content in files.items():
        if not re.fullmatch(r"README\.[^.\/]+\.md", name):
            continue
        locale = name[len("README.") : -len(".md")]
        if not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z][a-z]{3})?(?:-(?:[A-Z]{2}|[0-9]{3}))?", locale):
            raise ValueError(f"Invalid README locale — {name}")
        if not content or len(content) > 1024 * 1024:
            raise ValueError(f"Empty or oversized README — {name}")
        readmes[locale] = content.decode("utf-8")
    details = {
        "manifest": manifest,
        "authors": reg.get("authors", []),
        "source": source,
        "registration": registration,
        "metadataFiles": {
            name: content.decode("utf-8")
            for name, content in files.items()
            if name in ("plugin.json", "CHANGELOG.md", "README.md", "LICENSE", "NOTICE")
            or (name.startswith("README.") and name.endswith(".md") and "/" not in name)
            or (PurePosixPath(name).parent == PurePosixPath("locales") and name.endswith(".json"))
        },
        "kind": kind,
        "readmes": readmes,
        "changelog": files.get("CHANGELOG.md", b"").decode(),
        "files": {name: sha(content) for name, content in files.items()},
    }
    raw = encode(details)
    item = {
        **policy(reg),
        "registrationSha256": sha(registration.encode()),
        "id": manifest["id"],
        "version": reg["version"],
        "winc": manifest["winc"],
        "names": localize(manifest["name"], locales),
        "descriptions": localize(manifest.get("description", ""), locales),
        "platforms": manifest.get("platforms", []),
        "permissions": sorted(
            {p if isinstance(p, str) else p["kind"] for p in manifest.get("permissions", [])}
        ),
        "source": source,
        "kind": kind,
        "download": {
            "type": "github-archive",
            "url": f"https://codeload.github.com/{reg['repository']}/zip/{reg['commit']}",
            "filesSha256": sha(encode(details["files"])),
        },
        "detailSha256": sha(raw),
    }
    return item, raw


def artifact(root, folder, digest):
    if not SHA256.fullmatch(digest):
        raise ValueError(f"Invalid SHA-256 — {digest!r}")
    path = root / folder / (digest + ".json")
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError(f"Unexpected link — {path}")
    data = path.read_bytes()
    if sha(data) != digest:
        raise ValueError(f"Digest mismatch — {path}")
    return data


def verify(root, expected=None, *, historical=False, reused=None):
    raw = artifact(root, "snapshots", expected) if historical else (root / "index.json").read_bytes()
    digest = sha(raw)
    if expected is not None and digest != expected:
        raise ValueError("Unexpected snapshot")
    if not historical:
        artifact(root, "snapshots", digest)
    index = json.loads(raw)
    if (
        index["schemaVersion"] != 1
        or not isinstance(index["plugins"], list)
        or (
            index["registryCommit"] is not None and not re.fullmatch(r"[0-9a-f]{40}", index["registryCommit"])
        )
        or not isinstance(index["tool"], str)
        or not index["tool"].startswith(("winc ", "winc-registry "))
        or datetime.fromisoformat(index["publishedAt"]).tzinfo is None
    ):
        raise ValueError("Invalid catalog")
    ids, paths = set(), set()
    for item in index.get("withdrawn", []):
        source = item.get("source", {}) if isinstance(item, dict) else {}
        download = item.get("download", {}) if isinstance(item, dict) else {}
        commit = source.get("commit") if isinstance(source, dict) else None
        files_sha = download.get("filesSha256") if isinstance(download, dict) else None
        repository = (
            source.get("url", "").removeprefix("https://github.com/")
            if isinstance(source, dict) and isinstance(source.get("url"), str)
            else ""
        )
        official = repository.casefold() == REPOSITORY.casefold()
        owner_id = source.get("ownerId") if isinstance(source, dict) else None
        repository_id = source.get("repositoryId") if isinstance(source, dict) else None
        path = source.get("path") if isinstance(source, dict) else None
        archive_url = (
            f"https://codeload.github.com/{repository}/zip/{commit}" if repository and commit else None
        )
        if (
            not isinstance(item, dict)
            or item.get("id") in ids
            or not isinstance(item.get("id"), str)
            or not PLUGIN_ID.fullmatch(item["id"])
            or item.get("status") not in ("unlisted", "blocked")
            or not isinstance(item.get("version"), str)
            or not isinstance(source, dict)
            or not isinstance(download, dict)
            or not isinstance(commit, str)
            or not COMMIT_SHA.fullmatch(commit)
            or commit != commit.lower()
            or not isinstance(files_sha, str)
            or not SHA256.fullmatch(files_sha)
            or not re.fullmatch(
                r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}", repository
            )
            or not isinstance(owner_id, str)
            or not owner_id.isdigit()
            or int(owner_id) < 1
            or not isinstance(repository_id, str)
            or not repository_id.isdigit()
            or int(repository_id) < 1
            or not isinstance(source.get("official"), bool)
            or source["official"] != official
            or official != item["id"].startswith("winc.")
            or official
            and (owner_id != str(OWNER_ID) or repository_id != str(REPOSITORY_ID))
            or not isinstance(path, str)
            or not valid_source_path(path)
            or download.get("type") != "github-archive"
            or download.get("url") != archive_url
        ):
            raise ValueError("Invalid withdrawal")
        validate_blocked_commits(item)
        ids.add(item["id"])
    for item in index["plugins"]:
        if item["id"] in ids:
            raise ValueError("Duplicate plugin ID")
        ids.add(item["id"])
        if item.get("status") not in ("active", "deprecated"):
            raise ValueError("Invalid publication state")
        blocked = validate_blocked_commits(item)
        if item["source"]["commit"] in blocked:
            raise ValueError("Invalid publication state")
        replacement = item.get("replacement")
        if "replacement" in item and (
            not isinstance(replacement, str)
            or not PLUGIN_ID.fullmatch(replacement)
            or replacement == item["id"]
        ):
            raise ValueError("Invalid replacement")
        if item.get("status") == "active" and "replacement" in item:
            raise ValueError("An active plugin cannot specify a replacement")
        path = (item["source"]["url"].casefold(), item["source"]["path"].casefold())
        if path in paths:
            raise ValueError("Duplicate source")
        paths.add(path)
        if reused and item == reused.get(item["id"]):
            continue
        detail = artifact(root, "details", item["detailSha256"])
        record = json.loads(detail)
        hashes = record["files"]
        if not isinstance(hashes, dict) or not hashes:
            raise ValueError("Invalid source file list")
        validate_files(hashes)
        if any(not isinstance(value, str) or not SHA256.fullmatch(value) for value in hashes.values()):
            raise ValueError("Invalid source digest")
        files = {name: value.encode("utf-8") for name, value in record["metadataFiles"].items()}
        if any(name not in hashes or sha(content) != hashes[name] for name, content in files.items()):
            raise ValueError("Metadata differs from source")
        # Rebuild public metadata using source metadata and retain the remaining verified hashes.
        files.update({name: b"" for name in hashes if name not in files})
        rebuilt, metadata_detail = describe(record["registration"], files, item["source"]["committedAt"])
        rebuilt["download"]["filesSha256"] = sha(encode(hashes))
        rebuilt["detailSha256"] = sha(detail)
        expected_record = json.loads(metadata_detail)
        expected_record["files"] = hashes
        rebuilt_detail = encode(expected_record)
        if rebuilt != item or rebuilt_detail != detail:
            raise ValueError(f"Inconsistent catalog entry — {item['id']}")
    published_entries = {entry["id"]: entry for entry in index["plugins"]}
    for item in index["plugins"]:
        replacement = item.get("replacement")
        if replacement and (
            replacement not in published_entries or published_entries[replacement].get("status") != "active"
        ):
            raise ValueError("The replacement plugin must be active")
    return digest, index
