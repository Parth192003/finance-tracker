"""Finds patterns in your transactions. Nothing here touches the database or
the web page, which makes every function easy to test on its own.

Each transaction needs: date ('2026-12-26'), kind, category, note, cents.
"""
import calendar
import re
from datetime import date, timedelta
from statistics import median

MIN_DAYS_TO_PROJECT = 5   # Too early in the month, one purchase skews everything
MIN_REPEATS = 3           # Charges needed before we call something recurring
MIN_HISTORY = 5           # Purchases needed before we know what "normal" is
UNUSUAL_TIMES = 2.5       # How many times the normal amount counts as unusual
UNUSUAL_EXTRA = 2000      # ...and at least $20 more, so a $6 coffee isn't flagged


def only_spending(transactions):
    return [t for t in transactions if t["kind"] == "expense" and t["category"] != "Transfer"]


def project_month(transactions, today):
    """Guess this month's total spending if you keep going at the same pace.
    Returns None when it's too early in the month to tell."""
    if today.day < MIN_DAYS_TO_PROJECT:
        return None
    month = today.isoformat()[:7]
    this_month = [t for t in only_spending(transactions) if t["date"][:7] == month]
    so_far = sum(t["cents"] for t in this_month if t["date"] <= today.isoformat())
    days = calendar.monthrange(today.year, today.month)[1]
    # Purchases already entered with a later date still count.
    return max(round(so_far / today.day * days), sum(t["cents"] for t in this_month))


def store_name(note):
    """'SPOTIFY #1234' and 'Spotify 98' are the same store, so drop the extras."""
    return " ".join(re.sub(r"[^a-z]+", " ", note.lower()).split())


def find_recurring(transactions, today):
    """Find charges that repeat about once a month for about the same amount."""
    stores = {}
    for t in only_spending(transactions):
        if store_name(t["note"]) and t["date"] <= today.isoformat():
            stores.setdefault(store_name(t["note"]), []).append(t)
    found = []
    for charges in stores.values():
        if len(charges) < MIN_REPEATS:
            continue
        charges = sorted(charges, key=lambda t: t["date"])
        days = [date.fromisoformat(t["date"]) for t in charges]
        gaps = [(later - earlier).days for earlier, later in zip(days, days[1:])]
        usual = median(t["cents"] for t in charges)
        monthly = all(25 <= gap <= 36 for gap in gaps)
        steady = all(abs(t["cents"] - usual) <= usual * 0.2 for t in charges)
        still_active = (today - days[-1]).days <= 40
        if monthly and steady and still_active:
            found.append({"note": charges[-1]["note"], "cents": charges[-1]["cents"],
                          "next": (days[-1] + timedelta(days=round(median(gaps)))).isoformat()})
    return sorted(found, key=lambda r: r["cents"], reverse=True)


def find_unusual(transactions, month):
    """Find purchases this month that are far bigger than normal.

    A store you visit often is compared with itself, so groceries aren't judged
    against coffee. Otherwise we compare with the whole category. We use the
    median because, unlike the average, one huge purchase barely changes it."""
    spending = only_spending(transactions)
    found = []
    for t in spending:
        if t["date"][:7] != month:
            continue
        before = [e for e in spending if e["date"] < t["date"]]
        store = store_name(t["note"])
        history = [e["cents"] for e in before if store and store_name(e["note"]) == store]
        compared_with = t["note"]
        if len(history) < MIN_HISTORY:
            history = [e["cents"] for e in before if e["category"] == t["category"]]
            compared_with = t["category"]
        if len(history) < MIN_HISTORY:
            continue
        usual = median(history)
        if t["cents"] >= usual * UNUSUAL_TIMES and t["cents"] - usual >= UNUSUAL_EXTRA:
            found.append({"date": t["date"], "note": t["note"] or t["category"],
                          "compared_with": compared_with, "cents": t["cents"], "usual": round(usual)})
    return sorted(found, key=lambda u: u["cents"], reverse=True)
