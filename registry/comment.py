"""Post the registry check result from a trusted workflow_run job."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

MARKER = "<!-- winc-registry-review -->"
CHECKS = ("Registry check / 注册文件校验", "Registration review / 插件收录审核")


def api(endpoint, *, method="GET", body=None):
    args = ["gh", "api", f"repos/{os.environ['GITHUB_REPOSITORY']}/{endpoint}"]
    if body is not None:
        subprocess.run([*args, "-X", method, "-f", f"body={body}", "--silent"], check=True)
        return None
    return json.loads(subprocess.check_output(args))


def summary(data):
    # Treat the PR artifact as data only. Never copy arbitrary Markdown or URLs into the comment.
    changes, verified = data["changes"], data["verified"]
    if not isinstance(changes, list) or type(verified) is not int or verified < 0:
        raise ValueError
    if not changes:
        return ["No registration changes. / 注册信息无变化。"]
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
                flags.append("Manual / 人工审核")
            if item["process"]:
                flags.append("`process`")
            rows.append(f"| `{name}` | {old or '—'} | {new or '—'} | {' · '.join(flags) or '—'} |")
    lines = [
        f"Added / 新增 **{added}** · Changed / 修改 **{len(changes) - added - removed}** · Removed / 删除 **{removed}**",
        f"Verified / 本次核验 **{verified}** · Manual review / 需人工审核 **{manual}**",
    ]
    if process:
        lines.append(
            f"⚠️ Check commands and tools for `process` access. / 请核对 **{process}** 个插件的进程执行权限及外部工具。"
        )
    return lines + [
        f"<details><summary>Plugin details / 插件明细（{len(rows)}/{len(changes)}）</summary>",
        "| Plugin / 插件 | Before / 原版本 | After / 新版本 | Review / 复核项 |\n|---|---|---|---|\n"
        + "\n".join(rows),
        "</details>",
    ]


def render(run, jobs, report):
    results = {job["name"]: job["conclusion"] for job in jobs}
    passed = run["conclusion"] == "success" and all(results.get(name) == "success" for name in CHECKS)
    title = "✅ Checks passed / 校验通过" if passed else "❌ Checks incomplete or failed / 校验未通过"
    lines = [MARKER, f"### Winc Registry · {title}"]
    if passed:
        try:
            if report.stat().st_size > 1024 * 1024:
                raise ValueError
            lines.extend(summary(json.loads(report.read_bytes())))
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            lines.append("Details unavailable. See the run summary. / 明细不可用，请查看运行摘要。")
    else:
        lines.append("\n".join(f"- {name} — {results.get(name) or 'missing'}" for name in CHECKS))
        for job in jobs:
            if job["name"] in CHECKS and job["conclusion"] != "success":
                lines.append(f"[{job['name']} · Logs / 日志]({job['html_url']})")
    lines.append(f"[`{run['head_sha'][:7]}` · Full report / 完整报告]({run['html_url']})")
    return "\n\n".join(lines)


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
