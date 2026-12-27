"""Checks the web pages, the database and bank sync. Run with:  python -m pytest
Uses a temporary database, so your real data is never touched."""
import base64
import time
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

import app as tracker
import bank
import database
import demo

TOKEN = base64.b64encode(b"https://beta-bridge.simplefin.org/claim/x").decode()


@pytest.fixture
def web(tmp_path, monkeypatch):
    """A pretend browser with an empty database, made fresh for every test."""
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "test.db"))
    monkeypatch.setattr(bank, "ACCESS_FILE", Path(tmp_path, "access.txt"))
    monkeypatch.setitem(tracker.app.config, "SERVER_NAME", "127.0.0.1:5001")
    monkeypatch.setitem(tracker.app.config, "DEMO", False)
    database.create_tables()
    return tracker.app.test_client()


def add(web, amount, category, day="2026-12-05", note=""):
    return web.post("/add", data={"amount": amount, "category": category,
                                  "date": day, "note": note}, follow_redirects=True).text


def test_totals_are_exact(web):
    add(web, "500", "Job")
    add(web, "$12.50", "Food")
    assert "$487.40" in add(web, "0.10", "Food"), "left over should be 500 - 12.60"


def test_typed_html_is_shown_as_text(web):
    assert "<b>pizza" not in add(web, "5", "Food", note="<b>pizza</b>")


@pytest.mark.parametrize("bad", ["", "abc", "-5", "0", "nan"])
def test_bad_amounts_are_refused(web, bad):
    assert 'class="error"' in add(web, bad, "Food")
    assert database.get_transactions() == []


def test_months_are_kept_apart(web):
    add(web, "12.60", "Food")
    add(web, "40", "Gas", day="2026-11-20")
    assert database.get_spending_by_category("2026-12") == {"Food": 1260}


def test_budgets(web):
    add(web, "12.60", "Food")
    page = web.post("/budget", data={"category": "Food", "amount": "10", "month": "2026-12"},
                    follow_redirects=True).text
    assert "over by $2.60" in page
    web.post("/budget", data={"category": "Food", "amount": "0"})
    assert database.get_budgets() == {}


def test_delete(web):
    add(web, "5", "Food")
    web.post("/delete/1", data={"month": "2026-12"})
    assert database.get_transactions() == []


def test_export(web):
    add(web, "5", "Food", note="=1+1")
    text = web.get("/export").text
    assert "2026-12-05,expense,Food" in text
    assert "'=1+1" in text, "Excel must not run a note as a formula"


# Bank sync, using a pretend bank so nothing real is contacted.

def item(name, amount, text, **more):
    return {"id": name, "posted": int(time.time()) - 86400, "amount": amount,
            "description": text, **more}


@pytest.fixture
def pretend_bank(web):
    data = {"errlist": [], "accounts": [
        {"id": "A", "conn_id": "C", "currency": "USD", "transactions": [
            item("1", "-8.25", "DUNKIN #123"), item("2", "300.00", "PAYROLL HOTEL"),
            item("3", "-100.00", "Transfer to savings"),
            item("4", "-5.00", "HOLD", pending=True)]}]}
    claim = Mock(status_code=200, ok=True,
                 text="https://user:pass@beta-bridge.simplefin.org/simplefin")
    reply = Mock(status_code=200, ok=True, json=lambda: data)
    with patch.object(bank.requests, "post", return_value=claim), \
         patch.object(bank.requests, "get", return_value=reply) as get:
        page = web.post("/bank/connect", data={"token": TOKEN}, follow_redirects=True).text
        yield {"data": data, "get": get, "page": page}


def test_first_sync(pretend_bank):
    assert "New transactions: 3." in pretend_bank["page"]
    asked = pretend_bank["get"].call_args.kwargs
    assert asked["auth"] == ("user", "pass")
    assert asked["params"]["end-date"] - asked["params"]["start-date"] <= 90 * 86400
    rows = {t["note"]: t for t in database.get_transactions()}
    assert rows["DUNKIN #123"]["category"] == "Food"
    assert rows["PAYROLL HOTEL"]["category"] == "Job"
    assert "Transfer" not in database.get_spending_by_category(rows["DUNKIN #123"]["date"][:7])


def test_syncing_twice_adds_no_copies(pretend_bank):
    assert bank.sync() == (0, [])


def test_deleted_bank_transactions_stay_deleted(web, pretend_bank):
    dunkin = next(t for t in database.get_transactions() if t["note"] == "DUNKIN #123")
    web.post(f"/delete/{dunkin['id']}")
    bank.sync()
    assert len(database.get_transactions()) == 2


def test_bank_warnings_are_shown(web, pretend_bank):
    pretend_bank["data"]["errlist"] = [
        {"code": "con.auth", "msg": "Please log in to your bank again."}]
    assert "log in to your bank again" in web.post("/bank/sync", follow_redirects=True).text


def test_report_and_disconnect(web, pretend_bank):
    month = database.get_transactions()[0]["date"][:7]
    assert web.get(f"/report/{month}").status_code == 200
    web.post("/bank/disconnect")
    assert not bank.is_connected()


@pytest.mark.parametrize("bad", ["hello", base64.b64encode(b"https://evil.com/x").decode()])
def test_bad_setup_tokens_are_refused(web, bad):
    page = web.post("/bank/connect", data={"token": bad}, follow_redirects=True).text
    assert "SimpleFIN setup token" in page


def test_other_websites_are_blocked(web):
    assert web.post("/bank/sync", headers={"Origin": "https://evil.com"}).status_code == 403
    assert web.get("/", headers={"Host": "evil.com"}).status_code == 403


# Demo mode

def test_demo_page_shows_every_insight(web, monkeypatch):
    monkeypatch.setitem(tracker.app.config, "DEMO", True)
    demo.fill(date.today())
    page = web.get("/").text
    for text in ["Demo mode", "New headphones", "Spotify", "Netflix", "Gym membership"]:
        assert text in page
    assert "Setup token" not in page


@pytest.mark.parametrize("today", ["2026-01-01", "2024-02-29", "2026-12-31"])
def test_demo_works_on_any_day(web, today):
    demo.fill(date.fromisoformat(today))
    rows = [tuple(t) for t in database.get_transactions()]
    assert rows and max(t[1] for t in rows) <= today, "nothing should be in the future"
    demo.fill(date.fromisoformat(today))
    assert [tuple(t)[1:] for t in database.get_transactions()] == [t[1:] for t in rows]


def test_demo_cannot_touch_the_real_bank_link(web, monkeypatch):
    bank.ACCESS_FILE.write_text("https://user:pass@beta-bridge.simplefin.org/simplefin")
    monkeypatch.setitem(tracker.app.config, "DEMO", True)
    with patch.object(bank.requests, "get") as get:
        web.get("/")
        for action in ("connect", "sync", "disconnect"):
            assert web.post(f"/bank/{action}").status_code == 403
    assert not get.called
    assert bank.is_connected()
