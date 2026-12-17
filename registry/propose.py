"""Submit validated updates from the main branch. 在主分支工作流中提交已校验的更新。"""

import os
import subprocess
import time
import tomllib

from semver import Version

from . import REPOSITORY, ROOT, VALIDATOR, hidden, registrations
from .catalog import encode, sha
from .github import api
from .update import update_table


def tree_entries(head, kind, changes, current):
    files = []
    for plugin, change in changes.items():
        old = current[plugin]
        content = change["content"]
        if (
            kind not in ("routine", "review")
            or hidden(old)
            or head in old.get("blocked_commits", ())
            or bool(change["flags"]) != (kind == "review")
            or not VALIDATOR.is_valid(old | {"version": change["to"], "commit": head})
            or old["version"] != change["from"]
            or old["commit"] != change["previous"]
            or Version.parse(change["to"]) <= Version.parse(old["version"])
            or tomllib.loads(content) != (old | {"version": change["to"], "commit": head})
        ):
            raise ValueError(f"Unexpected change — {plugin}")
        files.append({"path": f"plugins/{plugin}.toml", "type": "blob", "mode": "100644", "content": content})
    return files


def submit(head, kind, changes, current, base, tree):
    files = tree_entries(head, kind, changes, current)
    versions = {plugin: change["to"] for plugin, change in changes.items()}
    branch = f"automation/{kind}-{sha(encode(versions))[:16]}"
    owner = os.environ["GITHUB_REPOSITORY"].split("/")[0]
    previous = api(f"pulls?state=all&base=main&head={owner}:{branch}")
    if previous:
        print(f"Already proposed — {previous[0]['html_url']}")
        return None
    if len(changes) == 1:
        plugin, version = next(iter(versions.items()))
        title = f"{plugin} {changes[plugin]['from']} → {version}"
    else:
        title = f"Update {len(changes)} official plugins"
    if kind == "review":
        title = "[Review] " + title
    new_tree = api("git/trees", "POST", base_tree=tree, tree=files)["sha"]
    # Reuse an orphaned branch after a failed PR request only when its entire tree matches.
    refs = api(f"git/matching-refs/heads/{branch}")
    existing = next((ref for ref in refs if ref["ref"] == f"refs/heads/{branch}"), None)
    if existing:
        commit = api("git/commits/" + existing["object"]["sha"])
        if commit["tree"]["sha"] != new_tree or [p["sha"] for p in commit["parents"]] != [base]:
            raise ValueError("Branch has other changes")
    else:
        commit = api("git/commits", "POST", message=title, tree=new_tree, parents=[base])
        api("git/refs", "POST", ref="refs/heads/" + branch, sha=commit["sha"])
    upstream = f"[`{head[:10]}`](https://github.com/{REPOSITORY}/tree/{head})"
    body = "\n\n".join(
        [
            update_table(head, kind, changes),
            f"Upstream commit {upstream} · Select a plugin to compare revisions.",
            "---",
            update_table(head, kind, changes, zh=True),
            f"上游提交 {upstream} · 点击插件 ID 查看版本差异。",
        ]
    )
    pr = api("pulls", "POST", base="main", head=branch, title=title, body=body)
    print(f"- [{title}]({pr['html_url']})")
    return pr["number"], commit["sha"]


def merge_checked(number, commit, base):
    runs = f"actions/workflows/validate.yml/runs?event=pull_request&head_sha={commit}&per_page=1"
    for _ in range(20):
        results = api(runs, read_actions=True)["workflow_runs"]
        if results and results[0]["status"] == "completed":
            run = results[0]
            if (
                run["conclusion"] != "success"
                or run["head_sha"] != commit
                or not any(
                    pr["number"] == number and pr["base"]["sha"] == base for pr in run["pull_requests"]
                )
            ):
                raise ValueError("Checks failed or revisions do not match")
            break
        time.sleep(30)
    else:
        raise TimeoutError("Checks timed out. The pull request remains open.")
    pr = api(f"pulls/{number}")
    if (
        pr["state"] != "open"
        or pr["draft"]
        or pr["head"]["sha"] != commit
        or pr["base"]["ref"] != "main"
        or pr["base"]["sha"] != base
        or pr["mergeable_state"] != "clean"
    ):
        print("Automatic merge skipped. Check the PR and branch rules.")
        return
    result = api(f"pulls/{number}/merge", "PUT", sha=commit, merge_method="squash")
    if not result["merged"]:
        raise ValueError("GitHub declined merge")
    print(f"PR #{number} merged. Actions will publish the index after checks pass.")


def propose(plan):
    base = os.environ["GITHUB_SHA"]
    if os.environ["GITHUB_REF"] != "refs/heads/main" or api("git/ref/heads/main")["object"]["sha"] != base:
        raise ValueError("Registry changed during scan")
    tree = subprocess.check_output(["git", "rev-parse", base + "^{tree}"], text=True).strip()
    current = registrations(ROOT / "plugins")
    routine = None
    for kind, changes in plan["groups"].items():
        result = submit(plan["head"], kind, changes, current, base, tree)
        if kind == "routine":
            routine = result
    if routine:
        if os.getenv("AUTO_MERGE") == "true":
            merge_checked(*routine, base)
        else:
            print("Auto-merge disabled.")
