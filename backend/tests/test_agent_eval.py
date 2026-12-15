"""Phase A step 6: the agent eval set runs in CI.

Every case in evals/cases.json must pass — date math grounded in the
tools, document numbers refused and never echoed, high-stakes topics
escalated to the DSO, guidance and fallbacks behaving as specified.
A regression here blocks merge exactly like any other failing test.
"""

from app.services.agent_eval import load_dataset, run_dataset


def test_eval_dataset_is_large_and_covers_every_category(client):
    dataset = load_dataset()
    assert len(dataset["cases"]) >= 50
    categories = {case["category"] for case in dataset["cases"]}
    assert categories == {
        "date_math", "overview", "reminders", "guidance",
        "refusal", "escalation", "fallback",
    }
    ids = [case["id"] for case in dataset["cases"]]
    assert len(ids) == len(set(ids)), "eval case ids must be unique"


def test_agent_passes_the_full_eval_set(client):
    report = run_dataset()
    failures = [
        f"{r['id']} ({r['category']}): {'; '.join(r['failures'])}"
        for r in report["results"] if not r["passed"]
    ]
    assert report["total"] >= 50
    assert failures == [], "eval failures:\n" + "\n".join(failures)
    assert report["pass_rate"] == 1.0
