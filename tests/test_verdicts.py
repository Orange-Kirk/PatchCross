import pytest

from patchcross.engine import CELLS, assess, classify, combine


@pytest.mark.parametrize(
    ("states", "tag"),
    [
        (("pass", "pass", "assertion", "pass"), "hidden"),
        (("pass", "absent", "assertion", "absent"), "removed"),
        (("pass", "pass", "pass", "assertion"), "new_break"),
        (("assertion", "assertion", "assertion", "assertion"), "base_failed"),
        (("absent", "pass", "absent", "pass"), "always_passed"),
        (("pass", "assertion", "pass", "pass"), "reproduced"),
        (("pass", "pass", "absent", "pass"), "uncertain"),
        (("pass", "skipped", "pass", "pass"), "uncertain"),
        (("pass", "pass", "pass", "pass"), "unchanged"),
    ],
)
def test_evidence(states, tag):
    assert tag in classify(states)


def test_retries_cannot_vote_away_flakes():
    def run(state):
        return {"items": {"test": {"outcome": state}}, "seconds": 0, "errors": []}

    combined = combine([run("pass"), run("assertion"), run("pass")])
    assert combined["cases"]["test"]["outcome"] == "unstable"


def test_changed_collection_also_counts_as_unstable():
    merged = combine(
        [
            {"items": {}, "seconds": 0, "errors": []},
            {"items": {"a": {"outcome": "pass"}}, "seconds": 0, "errors": []},
        ]
    )
    assert merged["cases"]["a"]["attempts"] == ["absent", "pass"]


def test_baseline_failure_does_not_count_as_new_regression():
    result = assess(
        {k: {"cases": {"old": {"outcome": "assertion"}}, "errors": []} for k in CELLS}, []
    )
    assert result["verdict"] == "review"
    assert "old_break" not in result["counts"]


def test_missing_or_different_settings_block_green():
    matrix = {
        k: {"cases": {"a": {"outcome": "assertion" if k == "base_new" else "pass"}}, "errors": []}
        for k in CELLS
    }
    assert assess(matrix, [])["verdict"] == "verified"
    assert assess(matrix, ["pytest.ini"])["verdict"] == "inconclusive"
    matrix["head_new"]["errors"].append("Collection failed")
    assert assess(matrix, [])["verdict"] == "inconclusive"
