"""Focused tests for published plugin lifecycle and ownership rules."""

import unittest

from registry import VALIDATOR, community, review
from registry.release import check_versions, check_withdrawn, validate_transfer


def source(owner="10", repository="20", commit="a" * 40):
    return {
        "ownerId": owner,
        "repositoryId": repository,
        "official": False,
        "url": "https://github.com/acme/plugin",
        "commit": commit,
        "path": "plugins/example",
    }


def published(status="active", commit="a" * 40, **fields):
    return {
        "id": "acme.example",
        "version": "1.0.0",
        "source": source(commit=commit),
        "download": {"type": "github-archive", "filesSha256": "d" * 64},
        "status": status,
        **fields,
    }


class LifecycleTests(unittest.TestCase):
    def test_nondefault_lifecycle_statuses_require_review_evidence(self):
        base = {
            "repository": "acme/plugin",
            "owner_id": 10,
            "repository_id": 20,
            "path": "plugins/example",
            "version": "1.0.0",
            "commit": "a" * 40,
        }
        self.assertTrue(VALIDATOR.is_valid(base))
        self.assertFalse(VALIDATOR.is_valid(base | {"status": "deprecated"}))
        self.assertFalse(VALIDATOR.is_valid(base | {"status": "unlisted"}))
        self.assertFalse(VALIDATOR.is_valid(base | {"blocked_commits": ["b" * 40]}))
        self.assertTrue(
            VALIDATOR.is_valid(
                base
                | {
                    "status": "deprecated",
                    "replacement": "acme.next",
                    "review": "https://github.com/DEEIX-AI/winc-registry/pull/123",
                }
            )
        )
        self.assertTrue(
            VALIDATOR.is_valid(
                base
                | {
                    "review": "https://github.com/DEEIX-AI/winc-registry/pull/124",
                    "transfer": {"from_owner_id": 8, "from_repository_id": 9},
                }
            )
        )

    def test_removal_is_reported_as_a_reviewed_lifecycle_change(self):
        old = {
            "commit": "a" * 40,
            "version": "1.0.0",
            "repository": "DEEIX-AI/winc-plugins",
            "path": "plugins/example",
        }
        lines, errors = review.compare({"acme.example": old}, {})
        self.assertFalse(errors)
        self.assertTrue(any("Removal" in line for line in lines))

    def test_community_status_and_transfer_changes_are_visible_in_pr_review(self):
        old = {
            "repository": "acme/plugin",
            "owner_id": 10,
            "repository_id": 20,
            "path": "plugins/example",
            "version": "1.0.0",
            "commit": "a" * 40,
            "authors": [],
        }
        new = old | {
            "owner_id": 11,
            "status": "deprecated",
            "replacement": "acme.next",
            "review": "https://github.com/DEEIX-AI/winc-registry/pull/2",
            "transfer": {
                "from_owner_id": 10,
                "from_repository_id": 20,
            },
        }
        rows, errors = community.compare({"acme.example": old}, {"acme.example": new})
        self.assertFalse(errors)
        self.assertIn("Status active → deprecated", rows[0])
        self.assertIn("Replacement `acme.next`", rows[0])
        self.assertIn("Ownership transfer", rows[0])

    def test_withdrawal_retains_blocked_state_and_all_blocked_shas(self):
        item = published("blocked", blockedCommits=["b" * 40])
        tombstone = review.withdrawal(item, {"status": "unlisted", "blockedCommits": ["b" * 40]})
        self.assertEqual(tombstone["status"], "blocked")
        self.assertEqual(tombstone["blockedCommits"], ["b" * 40])

    def test_withdrawal_must_keep_its_published_pin_and_revocations(self):
        old = published("active", blockedCommits=["b" * 40])
        withdrawn = {
            "id": old["id"],
            "version": old["version"],
            "source": old["source"],
            "download": old["download"],
            "status": "unlisted",
            "blockedCommits": [],
        }
        with self.assertRaisesRegex(ValueError, "Keep revoked SHAs"):
            check_withdrawn({old["id"]: old}, [withdrawn])
        withdrawn["blockedCommits"] = ["b" * 40]
        check_withdrawn({old["id"]: old}, [withdrawn])
        withdrawn["source"] = source(commit="c" * 40)
        with self.assertRaisesRegex(ValueError, "retain the published pin"):
            check_withdrawn({old["id"]: old}, [withdrawn])

    def test_blocked_release_cannot_be_republished_at_the_same_sha(self):
        old = published("blocked")
        with self.assertRaisesRegex(ValueError, "blocked release cannot be restored"):
            check_versions({old["id"]: old}, [old], (), {old["id"]: {}})

    def test_restoring_a_blocked_plugin_keeps_its_previous_sha_revoked(self):
        old = published("blocked")
        base = {
            "repository": "acme/plugin",
            "owner_id": 10,
            "repository_id": 20,
            "path": "plugins/example",
            "version": "2.0.0",
            "commit": "c" * 40,
            "status": "active",
            "review": "https://github.com/DEEIX-AI/winc-registry/pull/3",
        }
        with self.assertRaisesRegex(ValueError, "Keep the blocked pin revoked"):
            review.split_entries({"acme.example": base}, None, {"acme.example": old}, [], False)
        base["blocked_commits"] = [old["source"]["commit"]]
        pending, _, _ = review.split_entries({"acme.example": base}, None, {"acme.example": old}, [], False)
        self.assertIn("acme.example", pending)

    def test_ownership_transfer_needs_previous_identity_review_and_higher_version(self):
        old = published()
        item = old | {
            "version": "2.0.0",
            "source": source(owner="11", repository="21", commit="c" * 40),
        }
        registration = {
            "review": "https://github.com/DEEIX-AI/winc-registry/pull/4",
            "transfer": {
                "from_owner_id": 10,
                "from_repository_id": 20,
            },
        }
        check_versions({old["id"]: old}, [item], (), {old["id"]: registration})
        registration["transfer"]["from_owner_id"] = 99
        with self.assertRaisesRegex(ValueError, "previous IDs"):
            check_versions({old["id"]: old}, [item], (), {old["id"]: registration})

    def test_transfer_requires_the_published_previous_ids(self):
        old = published()
        item_source = source(owner="11", repository="21")
        registration = {
            "review": "https://github.com/DEEIX-AI/winc-registry/pull/5",
            "transfer": {
                "from_owner_id": 10,
                "from_repository_id": 20,
            },
        }
        validate_transfer("acme.example", item_source, old["source"], registration)
        registration["transfer"]["from_repository_id"] = 99
        with self.assertRaisesRegex(ValueError, "previous IDs"):
            validate_transfer("acme.example", item_source, old["source"], registration)


if __name__ == "__main__":
    unittest.main()
