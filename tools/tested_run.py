"""release.yml: has exactly this commit already passed every cloud test on pending, and are its zips still there?
  tested_run.py runs OWNER/REPO SHA runs.json     the ids of the runs that passed (GitHub's answer saved by "gh api")
  tested_run.py zips artifacts.json               exit 0 when both zips are still there

Only a push to pending of this repo counts: never a pull request (its zips could come from someone else's fork).
Reads files only; the workflow asks GitHub."""
import json
import sys

ZIPS = {"windows-zip", "macos-zip"}


def passed(repo, sha, answer):
    return [r["id"] for r in answer["workflow_runs"]
            if r["path"].split("@")[0] == ".github/workflows/test.yml" and r["head_sha"] == sha and r["event"] == "push"
            and r["head_branch"] == "pending" and r["conclusion"] == "success"
            and r["head_repository"]["full_name"].lower() == repo.lower()]


def has_zips(answer):
    return ZIPS <= {a["name"] for a in answer["artifacts"] if not a["expired"]}


def main(argv):
    with open(argv[-1], encoding="utf-8") as f:
        answer = json.load(f)
    if argv[0] == "zips":
        return 0 if has_zips(answer) else 1
    print(*passed(argv[1], argv[2], answer), sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
