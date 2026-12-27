"""Checks the pattern finding in insights.py. No database or web page needed."""
from datetime import date

import insights

TODAY = date(2026, 12, 10)


def buy(day, cents, note="Store", category="Food", kind="expense"):
    return {"date": day, "cents": cents, "note": note, "category": category, "kind": kind}


def monthly(note, amounts, day="05"):
    return [buy(f"2026-{month:02d}-{day}", cents, note)
            for month, cents in zip(range(12 - len(amounts) + 1, 13), amounts)]


def test_projection_keeps_the_same_pace():
    # $100 in 10 days is $310 over the 31 days of December.
    assert insights.project_month([buy("2026-12-01", 10000)], TODAY) == 31000


def test_projection_ignores_income_transfers_and_other_months():
    rows = [buy("2026-12-01", 10000), buy("2026-12-01", 99, kind="income"),
            buy("2026-12-01", 99, category="Transfer"), buy("2026-11-01", 99)]
    assert insights.project_month(rows, TODAY) == 31000


def test_projection_counts_purchases_entered_ahead():
    assert insights.project_month([buy("2026-12-30", 5000)], TODAY) == 5000


def test_no_projection_early_in_the_month():
    assert insights.project_month([buy("2026-12-01", 10000)], date(2026, 12, 4)) is None


def test_finds_a_subscription_even_if_the_bank_changes_the_number():
    rows = monthly("SPOTIFY #1", [1099, 1099]) + []
    rows[0]["note"] = "Spotify 998"
    rows.append(buy("2026-10-05", 1099, "spotify"))
    found = insights.find_recurring(rows, TODAY)
    assert [(r["cents"], r["next"]) for r in found] == [(1099, "2027-01-04")]


def test_two_charges_are_not_enough():
    assert insights.find_recurring(monthly("Spotify", [1099, 1099]), TODAY) == []


def test_changing_amounts_are_not_a_subscription():
    assert insights.find_recurring(monthly("Amazon", [1000, 4000, 2500]), TODAY) == []


def test_weekly_visits_are_not_a_subscription():
    rows = [buy(f"2026-11-{day}", 500, "Dunkin") for day in ("04", "11", "18", "25")]
    assert insights.find_recurring(rows, TODAY) == []


def test_cancelled_subscriptions_disappear():
    rows = monthly("Hulu", [799, 799, 799])
    assert insights.find_recurring(rows, date(2027, 3, 1)) == []


def test_finds_an_unusual_purchase():
    normal = [buy(f"2026-11-0{n}", 1000) for n in range(1, 6)]
    found = insights.find_unusual(normal + [buy("2026-12-05", 9000, "Feast")], "2026-12")
    assert [(u["note"], u["usual"]) for u in found] == [("Feast", 1000)]


def test_small_purchases_and_short_history_are_not_flagged():
    cheap = [buy(f"2026-11-0{n}", 200) for n in range(1, 6)]
    assert insights.find_unusual(cheap + [buy("2026-12-05", 900)], "2026-12") == []
    assert insights.find_unusual([buy("2026-11-01", 100), buy("2026-12-05", 9000)], "2026-12") == []


def test_a_store_is_compared_with_itself_first():
    coffee = [buy(f"2026-11-{n:02d}", 500, "Dunkin") for n in range(1, 21)]
    groceries = [buy(f"2026-11-0{n}", 4000, "Stop & Shop") for n in range(1, 6)]
    rows = coffee + groceries
    assert insights.find_unusual(rows + [buy("2026-12-05", 4200, "Stop & Shop")], "2026-12") == []
    found = insights.find_unusual(rows + [buy("2026-12-05", 15000, "Stop & Shop")], "2026-12")
    assert [(u["compared_with"], u["usual"]) for u in found] == [("Stop & Shop", 4000)]
