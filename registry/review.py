"""Review official plugin registrations. 核验上游与插件注册变更。"""

import html
import json
import os
import tempfile
from pathlib import Path

from semver import Version

from . import (
    REPOSITORY,
    ROOT,
    check_tracked_files,
    community,
    hidden,
    registrations,
)
from .build import (
    OUTPUT,
    check_cache,
    check_coverage,
    git,
    prepare,
    upstream_plugins,
    write_catalog,
)
from .catalog import OWNER_ID, REPOSITORY_ID, URL, encode, policy, sha
from .release import check_versions, published


def verify_repository(info):
    expected = {
        "id": REPOSITORY_ID,
        "full_name": REPOSITORY,
        "default_branch": "main",
        "visibility": "public",
        "private": False,
        "archived": False,
        "disabled": False,
        "fork": False,
    }
    if not isinstance(info, dict):
        raise TypeError("Invalid repository metadata / 仓库元数据格式无效")
    changed = [key for key, value in expected.items() if info.get(key) != value]
    if not isinstance(info.get("owner"), dict) or info["owner"].get("id") != OWNER_ID:
        changed.append("owner.id")
    if changed:
        raise ValueError("Upstream identity or status mismatch / 上游身份或状态异常 — " + ", ".join(changed))


def manifest(reg):
    path = f"{reg['path']}/plugin.json"
    return json.loads(git("show", f"{reg['commit']}:{path}"))


def review_flags(old, new):
    flags = []
    if "main" in old or "main" in new:
        flags.append("Unsupported main entry / 不支持顶层 main")
    for key, label in (
        ("permissions", "Permissions / 权限"),
        ("requires", "Dependencies / 外部依赖"),
        ("platforms", "Platforms / 平台"),
        ("winc", "Compatibility / 兼容范围"),
    ):
        if old.get(key) != new.get(key):
            flags.append(label)
    before = old.get("contributes", {})
    after = new.get("contributes", {})
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise TypeError("Invalid contributes / 清单贡献项必须是对象")
    if any(
        before.get(key) != after.get(key) for key in ("commands", "languageServers", "formatters", "fixers")
    ):
        flags.append("Commands or tools / 命令或工具")
    return flags


def source_changed(old, new):
    return old["commit"] != new["commit"] or old["path"] != new["path"]


def source_tree(reg):
    name = f"{reg['commit']}:{reg['path']}"
    return git("rev-parse", name).strip()


def update_flags(old, new):
    """Only known presentation changes qualify for unattended updates."""
    before, after = manifest(old), manifest(new)
    flags = review_flags(before, after)
    display = {"version", "name", "description"}
    # Missing keys, JSON null, booleans and numbers must remain distinct.
    if not flags:
        previous = {k: v for k, v in before.items() if k not in display}
        current = {k: v for k, v in after.items() if k not in display}
        if encode(previous) != encode(current):
            flags.append("Other manifest fields / 其他清单字段")
    paths = [":(literal)" + path + "/" for path in sorted({old["path"], new["path"]})]
    names = git("diff", "--name-only", "--no-renames", "-z", old["commit"], new["commit"], "--", *paths)
    for name in names.decode().split("\0"):
        if not name:
            continue
        path = new["path"]
        relative = name.removeprefix(path + "/")
        if relative in ("plugin.json", "README.md", "CHANGELOG.md") or (
            relative.startswith("README.") and relative.endswith(".md") and "/" not in relative
        ):
            continue
        if relative.startswith("locales/") and relative.endswith(".json") and relative.count("/") == 1:
            continue
        flags.append("Scripts or other files / 脚本或其他文件")
        break
    if Version.parse(new["version"]).prerelease:
        flags.append("Pre-release / 预发布版本")
    return flags


def compare(before, after, *, manual=None):
    rows, errors = [], []
    for plugin in sorted(before.keys() | after.keys()):
        old, new = before.get(plugin), after.get(plugin)
        if old == new:
            continue
        notes = []
        if old is None:
            notes.append("New registration / 首次收录")
            if not hidden(new):
                notes.extend(review_flags({}, manifest(new)))
                names = git("ls-tree", "-r", "--name-only", "-z", f"{new['commit']}:{new['path']}").split(
                    b"\0"
                )
                if any(name and not name.endswith((b".md", b".json", b".svg")) for name in names):
                    notes.append("Scripts or other files / 脚本或其他文件")
        elif new is None:
            notes.append("Removal / 下架")
        else:
            old_status = old.get("status", "active")
            new_status = new.get("status", "active")
            if old_status != new_status:
                notes.append(f"Status {old_status} → {new_status} / 状态变更")
            if old.get("replacement") != new.get("replacement") and new.get("replacement"):
                notes.append(f"Replacement / 替代插件 `{new['replacement']}`")
            if old.get("blocked_commits") != new.get("blocked_commits"):
                notes.append("Blocked commits / 封禁提交")
            if old.get("authors") != new.get("authors"):
                notes.append("Credits / 署名")
            if old["path"] != new["path"]:
                notes.append("Source directory / 来源目录")
            if source_changed(old, new) and not hidden(new):
                unchanged_move = (
                    old["path"] != new["path"]
                    and old["version"] == new["version"]
                    and source_tree(old) == source_tree(new)
                )
                if Version.parse(new["version"]) <= Version.parse(old["version"]) and not unchanged_move:
                    reason = "A source change requires a higher version / 更换提交或目录必须提升版本号"
                    errors.append(f"{plugin} — {reason}")
                    notes.append(reason)
                notes.extend(update_flags(old, new))
        link = f"{URL}/commit/{(new or old)['commit']}"
        if old and new and old["commit"] != new["commit"]:
            link = f"{URL}/compare/{old['commit']}..{new['commit']}"
        previous = old["version"] if old else "—"
        current = new["version"] if new else "—"
        if manual is not None and notes:
            manual.add(plugin)
        flags = " · ".join(notes) or "Update / 版本更新"
        rows.append(f"| [`{plugin}`]({link}) | {previous} | {current} | {flags} |")
    lines = ["### Registration changes / 注册变更", ""]
    if rows:
        lines.extend(
            [
                "| Plugin / 插件 | Before / 原版本 | After / 新版本 | Review / 复核项 |",
                "| --- | --- | --- | --- |",
                *rows,
                "",
                "Open plugin links to review upstream files and scripts. 请通过插件链接核对上游文件和脚本。",
            ]
        )
    else:
        lines.append("No registration changes. / 注册信息无变化。")
    return lines, errors


def upstream_report(current):
    issues = {}
    head, latest = upstream_plugins(issues)
    pinned = {reg["path"]: (plugin, reg["version"]) for plugin, reg in current.items()}
    changes = [f"{path} — {reason}" for path, reason in sorted(issues.items())]
    for path in sorted((pinned.keys() | latest.keys()) - issues.keys()):
        old, new = pinned.get(path), latest.get(path)
        if old != new:
            changes.append(f"{path}   {'@'.join(old) if old else '—'} → {'@'.join(new) if new else '—'}")
            continue
        commit = current[old[0]]["commit"]
        if commit != head and git("rev-parse", f"{commit}:{path}") != git("rev-parse", f"{head}:{path}"):
            changes.append(
                f"{path}   {'@'.join(old)}   Contents changed without a version bump / 同版本目录内容变化"
            )
    lines = [f"### [Upstream / 上游 main · {head[:10]}]({URL}/tree/{head})", ""]
    if changes:
        lines.extend(
            [
                "Review upstream changes / 请复核以下上游变更",
                "",
                "<pre>" + html.escape("\n".join(changes)) + "</pre>",
            ]
        )
    else:
        lines.append("All registered plugin directories match upstream. / 所有已登记的插件目录均与上游一致。")
    return lines


def review_files(base, proposal):
    if base.get("index.json") != proposal.get("index.json") or any(
        name.startswith("index.json/") for name in proposal
    ):
        raise ValueError("Actions generates index.json / 请勿在 PR 中修改自动生成的 index.json")
    changed = sorted(
        name
        for name in base.keys() | proposal.keys()
        if not name.startswith("plugins/") and base.get(name) != proposal.get(name)
    )
    if not changed:
        return []
    lines = ["### Other changed files / 其他变更文件", ""]
    if any(name.startswith((".github/", "registry/", "schemas/")) for name in changed):
        lines.extend(
            [
                "**Review changes to the checks or their dependencies. 请维护者复核校验规则、工作流或依赖的修改。**",
                "",
            ]
        )
    lines.extend(["<pre>" + html.escape("\n".join(repr(name) for name in changed)) + "</pre>", ""])
    return lines


def split_entries(current, directory, latest, lines, incremental):
    pending, reused, withdrawn = {}, {}, {}
    for plugin, old in latest.items():
        reg = current.get(plugin)
        if reg is None:
            # Keep the last identity, version and any revocations, even after deleting the TOML.
            withdrawn[plugin] = withdrawal(old, old)
            if old.get("status") not in ("blocked", "unlisted"):
                lines.append(f"- `{plugin}` — Unlist / 下架")
            continue
        status = policy(reg)
        prior = old.get("status", "active")
        revoked = set(old.get("blockedCommits", []))
        if not revoked.issubset(status.get("blockedCommits", [])):
            raise ValueError(f"{plugin} — Keep revoked SHAs / 更新时须保留已封禁的提交")
        if hidden(reg):
            source = old["source"]
            if (
                reg["commit"] != source["commit"]
                or reg["version"] != old["version"]
                or source["url"] != "https://github.com/" + reg["repository"]
                or reg["path"] != source["path"]
                or str(reg.get("owner_id", OWNER_ID)) != source["ownerId"]
                or str(reg.get("repository_id", REPOSITORY_ID)) != source["repositoryId"]
            ):
                raise ValueError(f"{plugin} — Withdraw the published pin / 下架时请保留已发布来源和版本")
            withdrawn[plugin] = withdrawal(old, status)
            if withdrawn[plugin] != old:
                lines.append(f"- `{plugin}` — **{status['status']}** · {reg.get('review', '')}")
            continue
        if prior in ("blocked", "unlisted"):
            if not reg.get("review"):
                raise ValueError(f"{plugin} — Link the restoration review / 恢复上架须提供审核链接")
            if prior == "blocked" and old["source"]["commit"] not in status.get("blockedCommits", []):
                raise ValueError(f"{plugin} — Keep the blocked pin revoked / 恢复插件时须继续封禁原来的 SHA")
            lines.append(f"- `{plugin}` — **Restore / 恢复上架** · {reg['review']}")
        elif incremental and old.get("registrationSha256") == sha(
            (directory / (plugin + ".toml")).read_bytes()
        ):
            reused[plugin] = old
            continue
        if (
            prior != status["status"]
            or revoked != set(status.get("blockedCommits", []))
            or old.get("replacement") != reg.get("replacement")
        ):
            lines.append(
                f"- `{plugin}` — {prior} → {status['status']} · {reg.get('review', '')} · {status.get('blockedCommits', [])}"
            )
        pending[plugin] = reg
    for plugin in current.keys() - latest.keys():
        if hidden(current[plugin]) or "transfer" in current[plugin]:
            raise ValueError(f"{plugin} — No published version / 尚无已发布版本")
        pending[plugin] = current[plugin]
    return pending, reused, withdrawn


def withdrawal(old, status):
    item = {key: old[key] for key in ("id", "source", "version", "download")}
    blocked = status.get("blocked_commits", status.get("blockedCommits", ()))
    item["status"] = (
        "blocked"
        if (
            status.get("status") == "blocked"
            or old.get("status") == "blocked"
            or old["source"]["commit"] in blocked
        )
        else "unlisted"
    )
    if blocked:
        item["blockedCommits"] = sorted(set(blocked))
    return item


def run(action, lines, *, candidate=None, upstream=False, complete=False, verified=False, incremental=False):
    if candidate is not None and action == "build":
        raise ValueError("Cannot export a PR / PR 不允许导出目录")
    base_files = check_tracked_files(ROOT)
    directory = candidate or ROOT / "plugins"
    if candidate is not None and (directory.parent / ".git").exists():
        proposal = check_tracked_files(directory.parent)
        if action == "review":
            lines.extend(review_files(base_files, proposal))
    current = registrations(directory)
    latest = published()
    pending, reused, withdrawn = split_entries(
        current, directory, latest, lines, incremental and not complete
    )
    official = {name: reg for name, reg in pending.items() if reg["repository"] == REPOSITORY}
    community_entries = {name: reg for name, reg in pending.items() if reg["repository"] != REPOSITORY}
    if action == "check" and not (upstream or complete):
        if incremental and os.getenv("GITHUB_OUTPUT"):
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
                print(f"official={str(bool(official)).lower()}", file=stream)
        return
    if incremental and official and action == "build" and not verified:
        raise ValueError("Official publication requires --metadata / 官方增量发布需核验仓库信息")
    if official and action == "review" and not verified:
        raise ValueError("Official review requires --metadata / 审核官方插件需要 --metadata")
    if official or complete:
        check_cache()
    if complete:
        check_coverage(official)
    before = registrations(ROOT / "plugins") if action == "review" and candidate is not None else {}
    (ROOT / ".cache").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT / ".cache") as tmp:
        work = Path(tmp)
        stage = work / "stage" if action == "build" else None
        items = prepare(official, directory, work, stage=stage)
        items += community.prepare(community_entries, directory, work, stage=stage)
        if action in ("review", "build"):
            check_versions(latest, items, (), current)
            for item in items:
                reg = current[item["id"]]
                if "transfer" in reg:
                    lines.append(f"- `{item['id']}` — **Ownership transfer / 维护权转交** · {reg['review']}")
        items.extend(reused.values())
        if action == "build":
            items.sort(key=lambda item: item["id"])
            digest = write_catalog(items, work, OUTPUT, withdrawn=withdrawn.values(), reused=reused)
            lines.extend([f"**Index SHA-256 / 索引摘要**  `{digest}`", ""])
    lines.append(
        f"Verified / 本次核验 **{len(pending)}** · Reused / 沿用 **{len(reused)}** · Withdrawn / 已下架 **{len(withdrawn)}**"
    )
    if action == "review" and candidate is not None:
        old_official = {name: reg for name, reg in before.items() if reg["repository"] == REPOSITORY}
        new_official = {name: reg for name, reg in current.items() if reg["repository"] == REPOSITORY}
        if any(
            name in before and (before[name]["repository"] == REPOSITORY) != (reg["repository"] == REPOSITORY)
            for name, reg in current.items()
        ):
            raise ValueError(
                "Changing official or community ownership is not permitted / 不允许变更官方或社区归属"
            )
        manual = set()
        report, errors = compare(old_official, new_official, manual=manual)
        old_community = {name: reg for name, reg in before.items() if reg["repository"] != REPOSITORY}
        new_community = {name: reg for name, reg in current.items() if reg["repository"] != REPOSITORY}
        rows, community_errors = community.compare(old_community, new_community)
        if rows:
            report.extend(
                [
                    "",
                    "### Community registrations / 社区插件",
                    "",
                    "| Plugin / 插件 | Before / 原版本 | After / 新版本 | Review / 复核项 |",
                    "| --- | --- | --- | --- |",
                    *rows,
                ]
            )
        errors.extend(community_errors)
        lines.extend(report)
        if errors:
            raise ValueError("\n".join(errors))
        if path := os.getenv("REGISTRY_REVIEW_PATH"):
            permissions = {item["id"]: item.get("permissions", []) for item in items}
            changes = [
                {
                    "id": name,
                    "before": before.get(name, {}).get("version"),
                    "after": current.get(name, {}).get("version"),
                    "manual": name in manual or name in old_community or name in new_community,
                    "process": "process" in permissions.get(name, []),
                }
                for name in sorted(before.keys() | current.keys())
                if before.get(name) != current.get(name)
            ]
            Path(path).write_bytes(encode({"verified": len(pending), "changes": changes}))
    elif official and action in ("review", "build") and not complete and not incremental:
        lines.extend(upstream_report(official))
