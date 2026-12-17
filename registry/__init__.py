"""Validate registrations and tracked files. 校验注册文件和 Git 跟踪的文件。"""

import json
import re
import subprocess
import tomllib
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schemas/registration.schema.json").read_bytes())
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA)
REPOSITORY = "DEEIX-AI/winc-plugins"
PLUGIN_ID = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+")


def valid_source_path(path):
    parts = PurePosixPath(path).parts
    return (
        len(parts) == 2
        and parts[0] == "plugins"
        and all(
            len(part.encode("utf-8")) <= 255
            and not part.startswith(".")
            and not part.endswith((".", " "))
            and part.casefold() != "__macosx"
            for part in parts
        )
        and "/".join(parts) == path
    )


def valid_identity(plugin, data):
    repository = data["repository"]
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?/[A-Za-z0-9_.-]{1,100}", repository):
        return False
    _, name = repository.split("/")
    if name in (".", "..") or name.lower().endswith(".git"):
        return False
    official = repository.casefold() == REPOSITORY.casefold()
    if official:
        return (
            repository == REPOSITORY
            and plugin.startswith("winc.")
            and not any(k in data for k in ("owner_id", "repository_id"))
        )
    return not plugin.startswith("winc.") and all(
        type(data.get(k)) is int and data[k] > 0 for k in ("owner_id", "repository_id")
    )


ARCHIVES = (
    ".zip",
    ".tar",
    ".tar.gz",
    ".tgz",
    ".tar.xz",
    ".tar.zst",
    ".tar.bz2",
    ".7z",
    ".rar",
    ".deb",
    ".rpm",
    ".dmg",
    ".exe",
    ".msi",
    ".wasm",
    ".app",
    ".pkg",
    ".whl",
    ".jar",
    ".dylib",
    ".so",
    ".dll",
    ".bin",
    ".class",
)


def check_tracked_files(root):
    """Read the Git index, including forced additions of ignored files."""
    records = subprocess.check_output(["git", "-C", str(root), "ls-files", "--stage", "-z"])
    files = {}
    blocked = []
    for record in records.split(b"\0")[:-1]:
        metadata, name = record.split(b"\t", 1)
        path = name.decode()
        lower = path.lower()
        if (
            lower.startswith(("dist/", ".cache/", ".venv/", "packages/"))
            or lower.endswith(ARCHIVES)
            or metadata.startswith((b"160000 ", b"120000 "))
        ):
            blocked.append(repr(path))
        files[path] = metadata
    if blocked:
        raise ValueError(
            "Remove generated files, links or submodules from Git / 请从 Git 中移除构建产物、链接或子模块 — "
            + ", ".join(blocked)
        )
    return files


def registrations(directory: Path):
    # Git omits the plugins directory until the first registration.
    if (
        directory.name == "plugins"
        and not directory.is_symlink()
        and not directory.exists()
        and (directory.parent / ".git").exists()
    ):
        return {}
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Expected a plugins directory / plugins 必须是目录")
    entries, sources, errors = {}, {}, []
    for entry in sorted(directory.iterdir()):
        if entry.is_symlink() or not entry.is_file() or entry.suffix != ".toml":
            errors.append(f"{entry.name!r} — Expected a regular TOML file / 请使用普通 TOML 文件")
            continue
        plugin = entry.stem
        if not PLUGIN_ID.fullmatch(plugin):
            errors.append(f"{entry.name!r} — Invalid Winc plugin ID / 插件 ID 无效")
            continue
        try:
            data = tomllib.loads(entry.read_text(encoding="utf-8"))
        except (UnicodeError, tomllib.TOMLDecodeError) as error:
            errors.append(f"{entry.name} — Cannot read TOML / 无法解析 TOML — {error}")
            continue
        issues = list(VALIDATOR.iter_errors(data))
        if issues:
            for issue in issues:
                errors.append(
                    f"{entry.name} {issue.json_path} — Invalid field / 字段不符合规范 — {issue.message}"
                )
            continue
        if not valid_identity(plugin, data):
            errors.append(f"{entry.name} — Invalid namespace or repository identity / 命名空间或来源身份无效")
            continue
        path = data["path"]
        if not valid_source_path(path):
            errors.append(f"{entry.name} — Invalid source path / 来源路径无效 — {path!r}")
            continue
        source = (data["repository"].casefold(), path.casefold())
        if source in sources:
            errors.append(f"{entry.name} — Duplicate source directory / 来源目录重复 — {sources[source]}")
        sources[source] = entry.name
        entries[plugin] = data
    if errors:
        raise ValueError("\n".join(errors))
    for plugin, reg in entries.items():
        status = reg.get("status", "active")
        replacement = reg.get("replacement")
        if replacement and (
            status != "deprecated"
            or replacement == plugin
            or replacement not in entries
            or entries[replacement].get("status", "active") != "active"
            or hidden(entries[replacement])
        ):
            raise ValueError(f"{plugin} — Invalid replacement / 请为弃用插件指定其他正常收录的插件")
        if (
            status in ("deprecated", "unlisted", "blocked") or "blocked_commits" in reg or "transfer" in reg
        ) and not reg.get("review"):
            raise ValueError(f"{plugin} — Link the review / 请在 review 中提供审核依据链接")
        transfer = reg.get("transfer")
        if transfer and (
            reg["repository"] == REPOSITORY
            or (transfer["from_owner_id"], transfer["from_repository_id"])
            == (reg["owner_id"], reg["repository_id"])
        ):
            raise ValueError(f"{plugin} — Invalid transfer / 仅社区插件的来源身份变更需要交接")
    return entries


def hidden(reg):
    return reg.get("status") in ("unlisted", "blocked") or reg["commit"] in reg.get("blocked_commits", ())
