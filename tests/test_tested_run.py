"""Publishing may use the zips that already passed on pending (tools/tested_run.py) - and only those."""
import json
import re

import pytest
import tested_run

REPO, SHA = "Yeep112/demo", "a" * 40


def answer(**change):
    run = {"id": 7, "path": ".github/workflows/test.yml", "head_sha": SHA, "event": "push", "head_branch": "pending",
           "conclusion": "success", "head_repository": {"full_name": REPO}}
    return {"workflow_runs": [dict(run, **change)]}


def test_the_run_that_passed_is_used(tmp_path, capsys):
    f = tmp_path / "runs.json"
    f.write_text(json.dumps(answer()), encoding="utf-8")
    assert tested_run.main(["runs", REPO, SHA, str(f)]) == 0
    assert capsys.readouterr().out == "7\n"


@pytest.mark.parametrize("change", [
    {"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": None}, {"head_sha": "b" * 40}, {"event": "pull_request"},
    {"head_branch": "claude/x"}, {"head_repository": {"full_name": "someone/demo"}}, {"path": ".github/workflows/other.yml"}])
def test_any_other_run_is_not(change):
    assert tested_run.passed(REPO, SHA, answer(**change)) == []


@pytest.mark.parametrize("names, expired, ok", [(["windows-zip", "macos-zip"], False, True), (["windows-zip"], False, False),
                                                (["windows-zip", "macos-zip"], True, False), ([], False, False)])
def test_both_zips_must_still_be_there(tmp_path, names, expired, ok):
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"artifacts": [{"name": n, "expired": expired} for n in names]}), encoding="utf-8")
    assert (tested_run.main(["zips", str(f)]) == 0) is ok


def test_the_release_workflow_never_skips_untested_files(root):
    text = (root / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "if: needs.tested.outputs.run == ''" in text
    assert re.search(r"needs\.test\.result == 'success' \|\| \(needs\.test\.result == 'skipped' && needs\.tested\.outputs\.run != ''\)", text)
