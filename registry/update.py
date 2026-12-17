"""Preview official plugin updates. 预览官方插件更新，不修改注册文件。"""

import html
import json
import os
import re
import subprocess
import tarfile
import tempfile
import tomllib
from collections import Counter
from pathlib import Path

import tomlkit
from semver import Version

from . import REPOSITORY, ROOT, VALIDATOR, hidden, registrations
from .build import check_cache, git, prepare, upstream_plugins
from .catalog import URL, encode
from .github import pending_plugins, request
from .review import update_flags, verify_repository

PENDING = "Open PR"
FAILED = "Validation failed"
NO_OFFICIAL = "No official plugins registered. Scan skipped."


def rewrite(text, expected):
    doc = tomlkit.parse(text)
    doc["version"] = expected["version"]
    doc["commit"] = expected["commit"]
    result = tomlkit.dumps(doc)
    if tomllib.loads(result) != expected:
        raise ValueError("Unexpected registration change")
    return result


def official_registrations():
    return {
        plugin: reg
        for plugin, reg in registrations(ROOT / "plugins").items()
        if reg["repository"] == REPOSITORY and not hidden(reg)
    }


def plan(entries, head, latest, issues, pending):
    registered = {entry["path"] for entry in entries.values()}
    counts = Counter(plugin for plugin, _ in latest.values())
    groups = {"routine": {}, "review": {}}
    # A rewritten upstream history must not silently replace the pinned sources.
    for commit in {old["commit"] for old in entries.values()} - {head}:
        git("merge-base", "--is-ancestor", commit, head)
    for path in latest.keys() - registered:
        issues[path] = "New plugin directory. Register manually"
    for plugin, old in entries.items():
        path = old["path"]
        if path not in latest:
            issues.setdefault(path, "Missing plugin.json")
            continue
        actual, version = latest[path]
        if actual != plugin or counts[plugin] != 1:
            issues[path] = "Changed or duplicate ID"
            continue
        if old["commit"] == head and old["version"] == version:
            continue
        new = old | {"version": version, "commit": head}
        if hidden(new):
            issues[path] = "Blocked commit"
            continue
        if not VALIDATOR.is_valid(new):
            issues[path] = "Invalid version"
            continue
        if Version.parse(version) <= Version.parse(old["version"]):
            if version != old["version"]:
                issues[path] = "Downgrade or equal precedence"
            elif git("rev-parse", f"{old['commit']}:{path}") != git("rev-parse", f"{head}:{path}"):
                issues[path] = "Changed without version bump"
            continue
        if pending is None:
            pending = pending_plugins()
        if plugin in pending:
            issues[path] = PENDING
            continue
        try:
            flags = update_flags(old, new)
            filename = plugin + ".toml"
            content = rewrite((ROOT / "plugins" / filename).read_text(encoding="utf-8"), new)
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / filename).write_text(content, encoding="utf-8")
                prepare({plugin: new}, work, work)
            groups["review" if flags else "routine"][plugin] = {
                "from": old["version"],
                "to": version,
                "previous": old["commit"],
                "content": content,
                "flags": flags,
            }
        except (
            ValueError,
            KeyError,
            TypeError,
            OSError,
            tarfile.TarError,
            subprocess.SubprocessError,
        ) as error:
            issues[path] = f"{FAILED} — {error}"
    return {kind: changes for kind, changes in groups.items() if changes}


REVIEW_LABELS_ZH = {
    "Permissions": "权限",
    "Dependencies": "外部依赖",
    "Platforms": "支持平台",
    "Compatibility": "兼容范围",
    "Commands or tools": "命令或工具",
    "Other manifest fields": "其他清单字段",
    "Scripts or other files": "脚本或其他文件",
    "Pre-release": "预发布版本",
    "Unsupported main entry": "不支持的主入口",
}


def update_table(head, kind, changes, *, zh=False):
    if zh:
        label = "需人工审核" if kind == "review" else "常规更新"
        header = "| 插件 | 当前版本 | 目标版本 | 复核项 |"
    else:
        label = "Manual review" if kind == "review" else "Routine updates"
        header = "| Plugin | Current | Proposed | Review |"
    lines = [f"### {label} ({len(changes)})", "", header, "| --- | --- | --- | --- |"]
    for plugin, item in changes.items():
        link = f"{URL}/compare/{item['previous']}..{head}"
        labels = [REVIEW_LABELS_ZH.get(flag, flag) if zh else flag for flag in item["flags"]]
        flags = " · ".join(labels) or "—"
        lines.append(f"| [`{plugin}`]({link}) | {item['from']} | {item['to']} | {flags} |")
    return "\n".join(lines)


def report(head, groups, issues):
    lines = [f"## [Upstream · {head[:10]}]({URL}/tree/{head})", ""]
    for kind, changes in groups.items():
        lines.extend([update_table(head, kind, changes), ""])
    if groups:
        lines.extend(["Select a plugin to compare revisions.", ""])
    pending = sorted(name for name, message in issues.items() if message == PENDING)
    if pending:
        lines.extend(
            [
                f"### Open PRs ({len(pending)})",
                "",
                "<pre>" + html.escape("\n".join(pending)) + "</pre>",
                "",
            ]
        )
    skipped = [f"{name} — {message}" for name, message in sorted(issues.items()) if message != PENDING]
    if skipped:
        lines.extend(
            [
                f"### Skipped ({len(skipped)})",
                "",
                "<pre>" + html.escape("\n".join(skipped)) + "</pre>",
            ]
        )
    if not groups and not issues:
        lines.append("All registered plugins are up to date.")
    return "\n".join(lines) + "\n"


def preview(*, head, open_prs, output):
    entries = official_registrations()
    if not entries:
        return NO_OFFICIAL
    check_cache()
    issues = {}
    revision, latest = upstream_plugins(issues)
    if head and head != revision:
        raise ValueError("Upstream changed during scan")
    excluded = None if open_prs else set()
    groups = plan(entries, revision, latest, issues, excluded)
    if os.getenv("GITHUB_ACTIONS") and any(reason.startswith(FAILED) for reason in issues.values()):
        print("::warning::Some plugins failed validation. See the summary.")
    if output and groups:
        with output.open("xb") as stream:
            stream.write(encode({"head": revision, "groups": groups}))
    elif (
        output and not issues and os.getenv("GITHUB_OUTPUT") and os.getenv("GITHUB_EVENT_NAME") == "schedule"
    ):
        (ROOT / ".cache/probe.json").replace(ROOT / ".cache/scan.json")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            print("clean=true", file=stream)
    return report(revision, groups, issues)


def probe():
    """Only a successful scheduled scan with no outstanding work can supply a checkpoint."""
    if not official_registrations():
        return NO_OFFICIAL
    registry = os.environ["GITHUB_SHA"]
    checkpoint = ROOT / ".cache/scan.json"
    previous = {}
    if os.environ["GITHUB_EVENT_NAME"] == "schedule" and checkpoint.is_file():
        try:
            saved = json.loads(checkpoint.read_bytes())
            if (
                isinstance(saved, dict)
                and saved.get("registry") == registry
                and isinstance(saved.get("head"), str)
                and re.fullmatch("[0-9a-f]{40}", saved["head"])
                and isinstance(saved.get("etag"), str)
                and saved["etag"].isascii()
                and saved["etag"].isprintable()
            ):
                previous = saved
        except ValueError:
            pass  # A damaged cache is a miss.
    ref, headers = request(REPOSITORY, "git/ref/heads/main", etag=previous.get("etag"))
    if ref is None and previous.get("etag"):
        return "Upstream unchanged (304)"
    head = ref["object"]["sha"]
    if (
        ref["ref"] != "refs/heads/main"
        or ref["object"]["type"] != "commit"
        or not re.fullmatch("[0-9a-f]{40}", head)
    ):
        raise ValueError("Invalid upstream ref")
    current = {"registry": registry, "head": head, "etag": headers.get("ETag", "")}
    if head == previous.get("head"):
        if current["etag"] and current["etag"] != previous["etag"]:
            checkpoint.write_bytes(encode(current))
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
                print("refreshed=true", file=stream)
        return "Same upstream commit"

    info, _ = request(REPOSITORY, "")
    verify_repository(info)
    checkpoint.parent.mkdir(exist_ok=True)
    (checkpoint.parent / "upstream.json").write_bytes(encode(info))
    if os.environ["GITHUB_EVENT_NAME"] == "schedule":
        (checkpoint.parent / "probe.json").write_bytes(encode(current))
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        print(f"head={head}", file=stream)
