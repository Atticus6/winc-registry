"""Post the registry check result from a trusted workflow_run job."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

MARKER = "<!-- winc-registry-review -->"
CHECKS = {"Registry check": "注册文件校验", "Registration review": "插件收录审核"}


def api(endpoint, *, method="GET", body=None):
    args = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{endpoint}"]
    if body is not None:
        subprocess.run([*args, "-X", method, "-f", f"body={body}", "--silent"], check=True)
        return None
    return json.loads(subprocess.check_output(args))


def summary(data, *, zh):
    # Never copy Markdown, links or executable content from a PR artifact.
    changes, verified = data["changes"], data["verified"]
    if not isinstance(changes, list) or type(verified) is not int or verified < 0:
        raise ValueError
    if not changes:
        return ["本次没有插件注册变更。" if zh else "No plugin registrations changed."]
    added = removed = manual = process = 0
    rows = []
    for item in changes:
        name, old, new = item["id"], item["before"], item["after"]
        if not re.fullmatch(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+", name) or len(name) > 255:
            raise ValueError
        if old is None and new is None:
            raise ValueError
        for version in (old, new):
            if version is not None and not re.fullmatch(r"[a-zA-Z0-9.+-]{1,128}", version):
                raise ValueError
        if type(item["manual"]) is not bool or type(item["process"]) is not bool:
            raise ValueError
        added += old is None
        removed += new is None
        manual += item["manual"]
        process += item["process"]
        if len(rows) < 50:
            flags = []
            if item["manual"]:
                flags.append("人工审核" if zh else "Manual review")
            if item["process"]:
                flags.append("`process`")
            rows.append(f"| `{name}` | {old or '—'} | {new or '—'} | {' · '.join(flags) or '—'} |")
    count = len(changes)
    counts = (added, count - added - removed, removed, verified, manual)
    labels = (
        ("新增", "修改", "删除", "已核验", "需人工审核")
        if zh
        else ("Added", "Changed", "Removed", "Verified", "Manual review")
    )
    lines = [" · ".join(f"{label} **{n}**" for label, n in zip(labels, counts, strict=True) if n)]
    if process:
        lines.append(
            f"{process} 个插件申请了 `process` 权限。请核对它们调用的命令和外部工具。"
            if zh
            else f"{process} {'plugin requests' if process == 1 else 'plugins request'} `process` access. Review the commands and external tools."
        )
    shown = str(count) if count == len(rows) else f"{len(rows)}/{count}"
    title = f"插件明细（{shown}）" if zh else f"Plugin details ({shown})"
    header = "| 插件 | 原版本 | 新版本 | 复核项 |" if zh else "| Plugin | Before | After | Review |"
    return lines + [
        f"<details><summary>{title}</summary>",
        "\n".join([header, "|---|---|---|---|", *rows]),
        "</details>",
    ]


def render(run, jobs, report):
    checks = {job["name"]: job for job in jobs}
    passed = run["conclusion"] == "success" and all(
        checks.get(name, {}).get("conclusion") == "success" for name in CHECKS
    )
    blocks = [[], []]
    if passed:
        titles = ("Checks passed", "自动校验通过")
        try:
            if report.stat().st_size > 1024 * 1024:
                raise ValueError
            data = json.loads(report.read_bytes())
            blocks = [summary(data, zh=False), summary(data, zh=True)]
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            blocks = [
                ["Plugin details are unavailable. See the full report."],
                ["插件明细不可用，请查看完整报告。"],
            ]
    else:
        titles = ("Checks failed or incomplete", "自动校验未通过")
        for name, zh in CHECKS.items():
            job = checks.get(name)
            if job and job["conclusion"] == "success":
                continue
            if job and job.get("html_url"):
                blocks[0].append(f"[{name} · View logs]({job['html_url']})")
                blocks[1].append(f"[{zh} · 查看日志]({job['html_url']})")
            else:
                blocks[0].append(f"{name} did not run.")
                blocks[1].append(f"未执行{zh}。")
    icon = "✅" if passed else "❌"
    sections = []
    for title, lines, link in zip(titles, blocks, ("Full report", "完整报告"), strict=True):
        heading = f"### {icon} {title}"
        footer = f"[{link}]({run['html_url']}) · `{run['head_sha'][:7]}`"
        sections.append("\n\n".join([heading, *lines, footer]))
    return MARKER + "\n\n" + "\n\n---\n\n".join(sections)


def post(run, report):
    # GitHub often leaves workflow_run.pull_requests empty for fork PRs.
    repo = run["head_repository"]
    if not repo:
        return
    query = urlencode(
        {"state": "open", "base": "main", "head": f"{repo['owner']['login']}:{run['head_branch']}"}
    )
    matches = [
        pr["number"]
        for pr in api(f"pulls?{query}")
        if pr["head"]["sha"] == run["head_sha"] and (pr["head"]["repo"] or {}).get("id") == repo["id"]
    ]
    if len(matches) != 1:
        return
    number = matches[0]
    runs = "actions/workflows/validate.yml/runs?event=pull_request&head_sha=" + run["head_sha"]
    for other in api(runs)["workflow_runs"]:
        if (
            other["head_branch"] == run["head_branch"]
            and (other["head_repository"] or {}).get("id") == repo["id"]
            and (other["run_number"], other["run_attempt"]) > (run["run_number"], run["run_attempt"])
        ):
            return
    jobs = api(f"actions/runs/{run['id']}/jobs")["jobs"]
    body = render(run, jobs, report)
    endpoint = f"issues/{number}/comments"
    page = 1
    while True:
        comments = api(f"{endpoint}?per_page=100&page={page}")
        for comment in comments:
            if (comment.get("user") or {}).get("login") == "github-actions[bot]" and comment[
                "body"
            ].startswith(MARKER):
                if comment["body"] != body:
                    api(f"issues/comments/{comment['id']}", method="PATCH", body=body)
                return
        if len(comments) < 100:
            break
        page += 1
    api(endpoint, method="POST", body=body)


if __name__ == "__main__":
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
    post(event["workflow_run"], Path(sys.argv[1]))
