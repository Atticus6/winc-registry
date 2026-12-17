"""Registry PR comments use GitHub's run identity and update only our bot's comment."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from registry import comment, update

RUN = {
    "id": 20,
    "run_number": 3,
    "run_attempt": 1,
    "head_sha": "a" * 40,
    "head_repository": {"id": 2, "owner": {"login": "author"}},
    "head_branch": "feat/plugin",
    "conclusion": "success",
    "html_url": "https://github.com/example/registry/actions/runs/20",
}
JOBS = [{"name": name, "conclusion": "success"} for name in comment.CHECKS]
CHANGE = {"id": "demo.one", "before": None, "after": "1.0.0", "manual": True, "process": True}


class CommentTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.report = Path(folder.name) / "review.json"
        self.report.write_text(json.dumps({"verified": 1, "changes": [CHANGE]}))
        self.head = {"sha": RUN["head_sha"], "repo": {"id": 2}}
        self.runs = [RUN]
        self.comments = []
        self.writes = []

    def api(self, endpoint, *, method="GET", body=None):
        if method != "GET":
            self.writes.append((method, endpoint, body))
        elif endpoint.startswith("pulls?"):
            self.assertIn("head=author%3Afeat%2Fplugin", endpoint)
            return [{"number": 4, "head": self.head}]
        elif endpoint.startswith("actions/workflows/"):
            return {"workflow_runs": self.runs}
        elif endpoint == "actions/runs/20/jobs":
            return {"jobs": JOBS}
        elif endpoint.startswith("issues/4/comments?"):
            return self.comments
        else:
            self.fail(endpoint)

    def post(self):
        with patch.object(comment, "api", self.api):
            comment.post(RUN, self.report)

    def test_create_then_edit_only_the_bot_comment_and_skip_identical_results(self):
        self.comments.append({"user": {"login": "author"}, "body": comment.MARKER})
        self.post()
        method, endpoint, body = self.writes.pop()
        self.assertEqual((method, endpoint), ("POST", "issues/4/comments"))
        for field in ("demo.one", "process", "新增 **1**", "需人工审核 **1**", RUN["html_url"]):
            self.assertIn(field, body)
        en, zh = body.split("\n\n---\n\n")
        self.assertNotRegex(en, "[一-鿿]")
        self.assertIn("1 plugin requests", en)
        self.assertIn("插件明细", zh)
        self.assertNotIn("Plugin details", zh)
        self.assertNotIn("Removed", body)
        self.assertEqual(body.count("<details>"), 2)
        bot = {"id": 10, "user": {"login": "github-actions[bot]"}, "body": comment.MARKER}
        self.comments.append(bot)
        self.post()
        self.assertEqual(self.writes.pop(), ("PATCH", "issues/comments/10", body))
        bot["body"] = body
        self.post()
        self.assertFalse(self.writes)

    def test_actions_and_review_checks_stay_in_sync(self):
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        checks = (workflows / "validate.yml").read_text()
        trigger = (workflows / "review-comment.yml").read_text()
        workflow_name = checks.splitlines()[0].removeprefix("name: ")
        self.assertIn(f'workflows: ["{workflow_name}"]', trigger)
        for name in comment.CHECKS:
            self.assertIn(f"    name: {name}\n", checks)
        for path in workflows.glob("*.yml"):
            self.assertNotRegex(path.read_text(), "[一-鿿]")

    def test_english_scan_and_localized_update_table(self):
        changes = {
            "demo.one": {"from": "1.0.0", "to": "1.1.0", "flags": ["Permissions"], "previous": "b" * 40}
        }
        head = RUN["head_sha"]
        report = update.report(head, {"review": changes}, {"plugins/two": update.PENDING})
        self.assertIn("Permissions", report)
        self.assertNotRegex(report, "[一-鿿]")
        table = update.update_table(head, "review", changes, zh=True)
        self.assertIn("权限", table)
        self.assertNotIn("Permissions", table)

    def test_ignore_stale_runs_and_other_forks(self):
        self.head["repo"]["id"] = 99
        self.post()
        self.head.update(repo={"id": 2}, sha="b" * 40)
        self.post()
        self.head["sha"] = RUN["head_sha"]
        self.runs.append(RUN | {"run_attempt": 2})
        self.post()
        self.assertFalse(self.writes)

    def test_failed_job_and_missing_or_invalid_data(self):
        failed = JOBS[1] | {"conclusion": "failure", "html_url": RUN["html_url"] + "/job/1"}
        body = comment.render(RUN | {"conclusion": "failure"}, [JOBS[0], failed], self.report)
        en, zh = body.split("\n\n---\n\n")
        self.assertNotRegex(en, "[一-鿿]")
        self.assertIn("Registration review", en)
        self.assertIn("插件收录审核", zh)
        self.assertNotIn("Registration review", zh)
        self.assertEqual(body.count(failed["html_url"]), 2)
        self.assertNotIn("校验通过", body)
        self.assertNotIn("demo.one", body)
        self.report.unlink()
        self.assertIn("明细不可用", comment.render(RUN, JOBS, self.report))
        self.report.write_text(json.dumps({"verified": 1, "changes": [CHANGE | {"after": "@someone"}]}))
        body = comment.render(RUN, JOBS, self.report)
        self.assertNotIn("@someone", body)
        self.assertIn("明细不可用", body)

    def test_count_all_changes_but_bound_the_table(self):
        rows = [CHANGE | {"id": f"demo.p{i}"} for i in range(51)]
        rows += [CHANGE | {"before": "0.9.0"}, CHANGE | {"before": "0.9.0", "after": None, "process": False}]
        text = "\n".join(comment.summary({"verified": 52, "changes": rows}, zh=True))
        for field in ("新增 **51**", "修改 **1**", "删除 **1**", "50/53"):
            self.assertIn(field, text)
        self.assertNotIn("demo.p50", text)
