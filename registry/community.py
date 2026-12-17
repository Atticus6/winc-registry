"""Validate community source identities and pinned Git trees without executing source code."""

import hashlib
import os
import subprocess

from semver import Version

from . import ROOT, hidden
from .build import catalog_entry, extract_archive
from .github import request

ENV = {
    "PATH": os.defpath,
    "HOME": "/dev/null",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": "/dev/null",
    "GIT_TERMINAL_PROMPT": "0",
}


def command(*args):
    return subprocess.check_output(
        ["git", "-c", "protocol.file.allow=never", "-c", "core.hooksPath=/dev/null", *map(str, args)],
        env=ENV,
        timeout=180,
        stderr=subprocess.PIPE,
    )


def verify_identity(info, reg):
    if not isinstance(info, dict) or not isinstance(info.get("owner"), dict):
        raise TypeError("Invalid GitHub repository metadata / GitHub 仓库元数据无效")
    if (
        info.get("id") != reg["repository_id"]
        or info["owner"].get("id") != reg["owner_id"]
        or info.get("full_name") != reg["repository"]
        or info.get("private") is not False
        or info.get("visibility") != "public"
        or info.get("archived") is not False
        or info.get("disabled") is not False
    ):
        raise ValueError("Community repository identity or status mismatch / 社区仓库身份或状态异常")
    branch = info.get("default_branch")
    if not isinstance(branch, str) or branch.startswith("-"):
        raise ValueError("Invalid default branch / 默认分支无效")
    command("check-ref-format", "refs/heads/" + branch)
    return branch


def open_repository(reg):
    info, _ = request(reg["repository"], "")
    branch = verify_identity(info, reg)
    url = "https://github.com/" + reg["repository"] + ".git"
    cache = ROOT / ".cache/repositories" / hashlib.sha256(reg["repository"].encode()).hexdigest()
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        command("clone", "--bare", "--", url, cache)
    if command("-C", cache, "config", "--get", "remote.origin.url").decode().strip() != url:
        raise ValueError("Unexpected community cache origin / 社区仓库缓存来源异常")
    command(
        "-C", cache, "fetch", "--no-tags", "origin", "+refs/heads/" + branch + ":refs/heads/registry-default"
    )
    return cache


def git(cache, *args):
    return command("-C", cache, *args)


def validate_commit(cache, reg):
    commit = reg["commit"]
    if git(cache, "rev-parse", commit + "^{commit}").decode().strip() != commit:
        raise ValueError("Invalid pinned commit / 固定提交无效")
    git(cache, "merge-base", "--is-ancestor", commit, "refs/heads/registry-default")


def extract(cache, reg, target):
    validate_commit(cache, reg)
    data = git(cache, "archive", reg["commit"], "--", ":(literal)" + reg["path"])
    extract_archive(data, target)


def prepare(entries, directory, work, *, stage=None):
    caches, items = {}, []
    for plugin, reg in sorted(entries.items()):
        repository = reg["repository"]
        identity = (reg["owner_id"], reg["repository_id"])
        if repository not in caches:
            caches[repository] = open_repository(reg), identity
        cache, expected = caches[repository]
        if identity != expected:
            raise ValueError("Conflicting repository identity / 同一仓库的身份不一致")
        target = work / "community" / hashlib.sha256((repository + plugin).encode()).hexdigest()
        extract(cache, reg, target)
        entry = directory / (plugin + ".toml")
        folder = target / reg["path"]
        date = git(cache, "show", "-s", "--format=%cI", reg["commit"]).decode().strip()
        items.append(catalog_entry(entry, folder, date, stage))
    return items


def compare(before, after):
    rows, errors = [], []
    for plugin in sorted(before.keys() | after.keys()):
        old, new = before.get(plugin), after.get(plugin)
        if old == new:
            continue
        reg = new or old
        url = "https://github.com/" + reg["repository"]
        notes = ["Manual review / 需人工审核"]
        if old and new:
            old_status = old.get("status", "active")
            new_status = new.get("status", "active")
            if old_status != new_status:
                notes.append(f"Status {old_status} → {new_status} / 状态变更")
            if old.get("replacement") != new.get("replacement") and new.get("replacement"):
                notes.append(f"Replacement / 替代插件 `{new['replacement']}`")
            if old.get("blocked_commits") != new.get("blocked_commits"):
                notes.append("Blocked commits / 封禁提交")
            if any(old[k] != new[k] for k in ("owner_id", "repository_id")):
                notes.append("Ownership transfer / 维护权交接，核对授权及来源")
            elif old["repository"] != new["repository"]:
                notes.append("Repository renamed, verify identity / 仓库名称变更，需核对身份")
            if old.get("authors") != new.get("authors"):
                notes.append("Credits / 署名变更")
            if old["path"] != new["path"]:
                notes.append("Source directory / 来源目录")
            if (old["commit"] != new["commit"] or old["path"] != new["path"]) and not hidden(new):
                unchanged_move = False
                if old["repository_id"] == new["repository_id"]:
                    cache = (
                        ROOT / ".cache/repositories" / hashlib.sha256(reg["repository"].encode()).hexdigest()
                    )
                    old_tree = old["commit"] + ":" + old["path"]
                    new_tree = new["commit"] + ":" + new["path"]
                    unchanged_move = (
                        old["path"] != new["path"]
                        and old["version"] == new["version"]
                        and git(cache, "rev-parse", old_tree) == git(cache, "rev-parse", new_tree)
                    )
                if Version.parse(new["version"]) <= Version.parse(old["version"]) and not unchanged_move:
                    errors.append(
                        plugin + " — Source changes require a higher version / 来源变更必须提升版本号"
                    )
        if old and new and old["repository_id"] == new["repository_id"] and old["commit"] != new["commit"]:
            url += "/compare/" + old["commit"] + ".." + new["commit"]
        else:
            url += "/commit/" + reg["commit"]
        rows.append(
            f"| [`{plugin}`]({url}) | {old['version'] if old else '—'} | {new['version'] if new else '—'} | {' · '.join(notes)} |"
        )
    return rows, errors
