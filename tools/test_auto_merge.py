import os
import unittest
from typing import Any
from unittest.mock import patch

from tools import auto_merge


def pull_request(**changes: object) -> dict[str, Any]:
    pr: dict[str, Any] = {
        "number": 7,
        "state": "open",
        "draft": False,
        "user": {"login": "john4IK-Oleksij"},
        "base": {"ref": "main"},
        "head": {"repo": {"id": 123}, "sha": "current-sha"},
        "mergeable_state": "clean",
    }
    pr.update(changes)
    return pr


def review(state: str = "APPROVED", sha: str = "current-sha") -> dict[str, Any]:
    return {
        "id": 1,
        "user": {"id": auto_merge.COPILOT_REVIEWER_ID},
        "state": state,
        "commit_id": sha,
        "submitted_at": "2026-01-01T00:00:00Z",
    }


class AutoMergeTests(unittest.TestCase):
    def test_only_own_non_draft_same_repository_prs_are_eligible(self) -> None:
        owner = "john4IK-Oleksij"
        self.assertTrue(auto_merge.eligible_pull_request(pull_request(), owner, 123))
        for pr in (
            pull_request(draft=True),
            pull_request(user={"login": "someone-else"}),
            pull_request(head={"repo": {"id": 456}, "sha": "current-sha"}),
            pull_request(head={"repo": None, "sha": "current-sha"}),
            pull_request(base={"ref": "other"}),
        ):
            with self.subTest(pr=pr):
                self.assertFalse(auto_merge.eligible_pull_request(pr, owner, 123))

    def test_latest_copilot_review_must_approve_current_head(self) -> None:
        self.assertTrue(auto_merge.copilot_approved_head([review()], "current-sha"))
        self.assertFalse(auto_merge.copilot_approved_head([review(sha="old")], "current-sha"))
        newer = review(state="COMMENTED")
        newer["id"] = 2
        self.assertFalse(auto_merge.copilot_approved_head([review(), newer], "current-sha"))
        other = review()
        other["user"] = {"id": 456}
        self.assertFalse(auto_merge.copilot_approved_head([other], "current-sha"))

    def test_merge_uses_reviewed_head_and_github_confirmation(self) -> None:
        pr = pull_request(mergeable_state="unstable")
        env = {
            "GITHUB_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "john4IK-Oleksij/Savoure",
            "GITHUB_REPOSITORY_ID": "123",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(auto_merge, "get_pages", side_effect=[[pr], [review()]]),
            patch.object(auto_merge, "request_json", side_effect=[pr, {"merged": True}]) as api,
        ):
            auto_merge.main()
        self.assertEqual(api.call_args_list[-1].kwargs["data"], {"sha": "current-sha"})

    def test_no_merge_when_review_is_stale_or_github_blocks(self) -> None:
        env = {
            "GITHUB_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "john4IK-Oleksij/Savoure",
            "GITHUB_REPOSITORY_ID": "123",
        }
        for state, reviews in (("blocked", []), ("clean", [review(sha="old")])):
            pr = pull_request(mergeable_state=state)
            pages = [[pr]]
            if state == "clean":
                pages.append(reviews)
            with (
                self.subTest(state=state),
                patch.dict(os.environ, env),
                patch.object(auto_merge, "get_pages", side_effect=pages),
                patch.object(auto_merge, "request_json", return_value=pr) as api,
            ):
                auto_merge.main()
                self.assertEqual(api.call_count, 1)

    def test_unconfirmed_merge_is_an_error(self) -> None:
        pr = pull_request()
        env = {
            "GITHUB_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "john4IK-Oleksij/Savoure",
            "GITHUB_REPOSITORY_ID": "123",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(auto_merge, "get_pages", side_effect=[[pr], [review()]]),
            patch.object(auto_merge, "request_json", side_effect=[pr, {"merged": False}]),
            self.assertRaises(RuntimeError),
        ):
            auto_merge.main()

    def test_api_pagination_includes_later_reviews(self) -> None:
        with patch.object(
            auto_merge, "request_json", side_effect=[[review()] * 100, [review(state="COMMENTED")]]
        ) as api:
            reviews = auto_merge.get_pages("test-token", "/reviews")
        self.assertEqual(len(reviews), 101)
        self.assertIn("page=2", api.call_args_list[1].args[1])

    def test_refuses_to_run_in_another_repository(self) -> None:
        env = {
            "GITHUB_TOKEN": "test-token",
            "GITHUB_REPOSITORY": "someone/other",
            "GITHUB_REPOSITORY_ID": "123",
        }
        with (
            patch.dict(os.environ, env),
            patch.object(auto_merge, "request_json") as api,
            self.assertRaises(ValueError),
        ):
            auto_merge.main()
        api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
