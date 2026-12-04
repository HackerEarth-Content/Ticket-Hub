from refund_pipeline.engine import evaluate

OK = {
    "online_plan": True,
    "cancelled": True,
    "credits_used": True,
    "last_amount": "400",
}


def test_all_pass_at_exact_limit():
    passed, steps = evaluate(OK, 400)
    assert passed and len(steps) == 4


def test_each_rule_stops_the_chain():
    for field, step, n in [
        ("online_plan", "online_plan", 1),
        ("cancelled", "plan_cancelled", 2),
        ("credits_used", "credits_used", 3),
    ]:
        passed, steps = evaluate({**OK, field: False}, 400)
        assert not passed and steps[-1]["step"] == step and len(steps) == n


def test_amount_over_limit_and_unreadable():
    passed, steps = evaluate({**OK, "last_amount": "400.01"}, 400)
    assert not passed and steps[-1]["step"] == "amount_limit"
    passed, steps = evaluate({**OK, "last_amount": ""}, 400)
    assert not passed and "unreadable" in steps[-1]["detail"]
