from dashboard.billing import _COLUMNS, is_valid_admin_email, parse_billing


def test_parse_billing_row():
    row = {t: "No" for t in _COLUMNS} | {
        "Admin account": "a@b.c (Co)",
        "Last billed amount": "10.5",
    }
    row["Whether the account is on an online plan (Yes/No)"] = "Yes"
    out = parse_billing({"rows": [row]})
    assert out["online_plan"] is True and out["cancelled"] is False
    assert out["last_amount"] == "10.5" and out["account"] == "a@b.c (Co)"


def test_parse_billing_unknown_email():
    assert parse_billing({"rows": [{"Note": "not found"}]}) is None
    assert parse_billing({"rows": []}) is None


def test_admin_email_validation_blocks_script_injection():
    assert is_valid_admin_email("sneha@midships.io") and is_valid_admin_email(
        "a.b+c@x-y.co.uk"
    )
    for bad in [
        'a@b.com"; import os #',
        "a@b.com\\",
        "{{x}}@b.com",
        "a b@c.com",
        "a@b",
        "",
    ]:
        assert not is_valid_admin_email(bad)
