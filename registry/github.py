"""Authenticated, serial GitHub requests for the update workflow."""

import json
import os
import time
from http.client import HTTPSConnection

from .catalog import encode


def request(repository, endpoint, *, method="GET", etag=None, read_actions=False, fields=None):
    token = os.environ["ACTIONS_READ_TOKEN" if read_actions else "GH_TOKEN"]
    headers = {
        "User-Agent": "winc-registry",
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if etag:
        headers["If-None-Match"] = etag
    if fields:
        headers["Content-Type"] = "application/json"
    if method != "GET":
        time.sleep(1)  # Space out mutations and never replay them automatically.
    for attempt in range(3):
        connection = HTTPSConnection("api.github.com", timeout=30)
        try:
            connection.request(
                method,
                f"/repos/{repository}/{endpoint}".rstrip("/"),
                encode(fields) if fields else None,
                headers,
            )
            response = connection.getresponse()
            body = response.read()
        finally:
            connection.close()
        status, info = response.status, response.headers
        if status == 304 and etag:
            return None, info
        if 200 <= status < 300:
            return json.loads(body), info
        exhausted = info.get("X-RateLimit-Remaining") == "0"
        limited = status == 429 or (
            status == 403 and (exhausted or "Retry-After" in info or b"secondary rate limit" in body.lower())
        )
        if not limited:
            raise ValueError(f"GitHub {method} {endpoint} — HTTP {status}")
        wait = int(info.get("Retry-After", 0))
        if exhausted:
            wait = max(wait, int(info.get("X-RateLimit-Reset", 0)) - int(time.time()) + 1)
        if wait <= 0:
            wait = 60 * (2**attempt)
        if method != "GET" or attempt == 2 or wait > 120:
            raise ValueError(f"GitHub HTTP {status} — Rate limited / 已限流，请在 {wait} 秒后重试")
        time.sleep(wait)


def api(endpoint, method="GET", *, read_actions=False, **fields):
    data, _ = request(
        os.environ["GITHUB_REPOSITORY"], endpoint, method=method, read_actions=read_actions, fields=fields
    )
    return data


def pending_plugins():
    """Collect filenames only if the scan actually found an eligible upgrade."""

    def pages(endpoint):
        separator = "&" if "?" in endpoint else "?"
        for page in range(1, 31):
            time.sleep(0.25)
            items = api(f"{endpoint}{separator}per_page=100&page={page}")
            yield from items
            if len(items) < 100:
                return
        raise ValueError("PR query reached the page limit / PR 查询达到分页上限，已中止更新")

    pending = set()
    for pr in pages("pulls?state=open&base=main"):
        for item in pages(f"pulls/{pr['number']}/files"):
            for key in ("filename", "previous_filename"):
                name = item.get(key, "")
                if name.startswith("plugins/") and name.endswith(".toml"):
                    pending.add(name[8:-5])
    return pending
