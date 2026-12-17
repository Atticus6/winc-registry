"""Verify official plugin registrations and build the v1 catalog. 校验官方插件注册信息并构建 v1 目录。"""

import io
import json
import os
import subprocess
import tarfile
from datetime import UTC, datetime

from . import ROOT
from .catalog import URL, describe, encode, sha, verify
from .manifest import parse_manifest

CACHE = ROOT / ".cache/winc-plugins.git"
OUTPUT = ROOT / "dist/plugins/v1"


def git(*args):
    return subprocess.check_output(["git", "-C", str(CACHE), *args])


def unpack(commit, target, paths):
    if git("rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError(f"Expected a Git commit / 请指定 Git 提交 — {commit}")
    ancestor = subprocess.run(
        ["git", "-C", str(CACHE), "merge-base", "--is-ancestor", commit, "refs/heads/main"],
        check=False,
    )
    if ancestor.returncode:
        raise ValueError(f"Commit outside upstream main history / 提交不在上游 main 历史中 — {commit}")
    # Archive only registered directories. Treat each path as a literal Git pathspec.
    selected = [":(literal)" + path for path in sorted(paths)]
    extract_archive(git("archive", commit, "--", *selected), target)


def extract_archive(data, target):
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        for member in archive:
            if not (member.isfile() or member.isdir()):
                raise ValueError(f"Unsupported archive entry / 不支持的归档条目 — {member.name}")
            archive.extract(member, target, filter="data")


def catalog_entry(entry, folder, committed_at, stage=None):
    """Record the exact source files without running plugin code or creating an archive."""
    files = {}
    total = 0
    for path in folder.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Unsupported source link / 不支持源码链接 — {path}")
        if path.is_file():
            size = path.stat().st_size
            total += size
            if size > 64 * 1024 * 1024 or total > 256 * 1024 * 1024 or len(files) >= 10000:
                raise ValueError("Source exceeds size limit / 源码超出大小限制")
            files[path.relative_to(folder).as_posix()] = path.read_bytes()
    item, detail = describe(entry.read_text(encoding="utf-8"), files, committed_at)
    if item["id"] != entry.stem:
        raise ValueError(f"{entry.name}: ID differs from plugin.json / 插件 ID 与清单不一致")
    if stage is not None:
        dest = stage / "details" / (item["detailSha256"] + ".json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(detail)
    return item


def check_cache():
    if not CACHE.is_dir():
        raise ValueError("Clone the official repository / 请按 docs/publication.zh-CN.md 创建上游缓存")
    if git("config", "--get", "remote.origin.url").decode().strip() != URL + ".git":
        raise ValueError("Unexpected origin URL / 缓存的上游地址与官方仓库不匹配")


def upstream_plugins(issues=None):
    head = git("rev-parse", "refs/heads/main").decode().strip()
    paths = git("ls-tree", "-r", "--name-only", "-z", head).decode().split("\0")
    plugins = {}
    for path in paths:
        parts = path.split("/")
        if len(parts) == 3 and parts[0] == "plugins" and parts[-1] == "plugin.json":
            directory = "/".join(parts[:-1])
            try:
                data = parse_manifest(git("show", f"{head}:{path}"))
                if not isinstance(data["id"], str) or not isinstance(data["version"], str):
                    raise TypeError("Expected string ID and version / ID 和版本必须是字符串")
                plugins[directory] = (data["id"], data["version"])
            except (ValueError, KeyError, TypeError) as error:
                if issues is None:
                    raise ValueError(f"{path}: {error}") from error
                issues[directory] = f"Invalid manifest / 清单无效 — {error}"
    return head, plugins


def check_coverage(entries):
    _, latest = upstream_plugins()
    expected = {path: item[0] for path, item in latest.items()}
    actual = {reg["path"]: plugin for plugin, reg in entries.items()}
    if expected != actual:
        raise ValueError(
            f"Directory or ID mismatch / 目录或 ID 不一致 — {sorted(expected.items() ^ actual.items())}"
        )


def prepare(entries, directory, work, *, stage=None):
    """Validate each pinned source. Only builds write the detail files."""
    paths = {}
    for reg in entries.values():
        paths.setdefault(reg["commit"], set()).add(reg["path"])
    dates = {}
    for commit, selected in paths.items():
        unpack(commit, work / commit, selected)
        dates[commit] = git("show", "-s", "--format=%cI", commit).decode().strip()
    items = []
    for plugin, reg in sorted(entries.items()):
        entry = directory / (plugin + ".toml")
        folder = work / reg["commit"] / reg["path"]
        try:
            items.append(catalog_entry(entry, folder, dates[reg["commit"]], stage))
        except (KeyError, TypeError, OSError, ValueError) as error:
            raise ValueError(f"{entry.name} — Plugin validation failed / 插件校验失败 — {error}") from error
    return items


def write_catalog(items, work, output, *, withdrawn=(), reused=None):
    stage = work / "stage"
    index = output / "index.json"
    # A dirty or uncommitted checkout has no authoritative registry revision.
    revision = subprocess.check_output(["git", "-C", ROOT, "status", "--porcelain"])
    commit = (
        None
        if revision
        else subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"]).decode().strip()
    )
    content = {
        "schemaVersion": 1,
        "plugins": items,
        "withdrawn": sorted(withdrawn, key=lambda item: item["id"]),
        "registryCommit": commit,
        "tool": "winc-registry 1",
    }
    epoch = os.environ.get("SOURCE_DATE_EPOCH")
    stamp = datetime.fromtimestamp(int(epoch), UTC).isoformat() if epoch else datetime.now(UTC).isoformat()
    if index.exists() and not epoch:
        previous = json.loads(index.read_bytes())
        previous_stamp = previous.pop("publishedAt")
        if previous == content:
            stamp = previous_stamp
    data = encode({**content, "publishedAt": stamp})
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("Index exceeds Winc's 16 MiB limit / 索引超出 Winc 的 16 MiB 上限")
    snapshot = sha(data)
    (stage / "snapshots").mkdir(parents=True)
    (stage / "snapshots" / (snapshot + ".json")).write_bytes(data)
    (stage / "index.json").write_bytes(data)
    verify(stage, snapshot, reused=reused)
    (stage / "index.json").rename(work / "index.json")
    for artifact in stage.rglob("*"):
        if artifact.is_file():
            dest = output / artifact.relative_to(stage)
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.replace(artifact, dest)
    os.replace(work / "index.json", index)
    return snapshot
