import json
import os
from typing import Any, TypeGuard
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

COPILOT_REVIEWER_ID = 175728472


def is_json_object(value: object) -> TypeGuard[dict[str, Any]]:
    return isinstance(value, dict)


def is_json_list(value: object) -> TypeGuard[list[Any]]:
    return isinstance(value, list)


def request_json(token: str, path: str, *, data: dict[str, str] | None = None) -> Any:
    request = Request(
        f"https://api.github.com{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "Savoure-auto-merge",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="PUT" if data is not None else "GET",
    )
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def get_pages(token: str, path: str, **params: str) -> list[Any]:
    items: list[Any] = []
    page = 1
    while True:
        query = urlencode({**params, "per_page": 100, "page": page})
        result = request_json(token, f"{path}?{query}")
        if not is_json_list(result):
            raise ValueError(f"Expected a list from {path}")
        items.extend(result)
        if len(result) < 100:
            return items
        page += 1


def eligible_pull_request(pr: dict[str, Any], owner: str, repository_id: int) -> bool:
    head_repo = pr["head"]["repo"]
    return (
        pr["state"] == "open"
        and not pr["draft"]
        and pr["user"]["login"].casefold() == owner.casefold()
        and pr["base"]["ref"] == "main"
        and head_repo is not None
        and head_repo["id"] == repository_id
    )


def copilot_approved_head(reviews: list[dict[str, Any]], head_sha: str) -> bool:
    submitted = [
        review
        for review in reviews
        if review["user"] is not None
        and review["user"]["id"] == COPILOT_REVIEWER_ID
        and review["submitted_at"] is not None
    ]
    if not submitted:
        return False
    latest = max(submitted, key=lambda review: (review["submitted_at"], review["id"]))
    return latest["state"] == "APPROVED" and latest["commit_id"] == head_sha


def main() -> None:
    token = os.environ["GITHUB_TOKEN"]
    repository = os.environ["GITHUB_REPOSITORY"]
    owner, name = repository.split("/", 1)
    if (owner.casefold(), name.casefold()) != ("john4ik-oleksij", "savoure"):
        raise ValueError("Auto-merge is restricted to the Savoure repository")
    repository_id = int(os.environ["GITHUB_REPOSITORY_ID"])
    root = f"/repos/{quote(owner, safe='')}/{quote(name, safe='')}"

    for candidate in get_pages(token, f"{root}/pulls", state="open", base="main"):
        if not is_json_object(candidate):
            raise ValueError("Expected a pull request object")
        if not eligible_pull_request(candidate, owner, repository_id):
            continue
        number = candidate["number"]
        pr = request_json(token, f"{root}/pulls/{number}")
        if not is_json_object(pr):
            raise ValueError(f"PR #{number}: expected a pull request object")
        if not eligible_pull_request(pr, owner, repository_id):
            continue
        if pr["mergeable_state"] not in ("clean", "unstable"):
            print(f"PR #{number}: waiting for GitHub merge requirements.")
            continue
        sha = pr["head"]["sha"]
        reviews = get_pages(token, f"{root}/pulls/{number}/reviews")
        if not copilot_approved_head(reviews, sha):
            print(f"PR #{number}: waiting for Copilot approval of the current commit.")
            continue
        result = request_json(token, f"{root}/pulls/{number}/merge", data={"sha": sha})
        if not is_json_object(result) or result.get("merged") is not True:
            raise RuntimeError(f"PR #{number}: GitHub did not confirm the merge")
        print(f"PR #{number}: merged.")


if __name__ == "__main__":
    main()
