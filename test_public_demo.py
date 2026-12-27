"""Checks the public demo website: visitors stay apart and real data stays out."""
import os
import subprocess
import sys
import time
import tomllib
import uuid
from datetime import date
from pathlib import Path

import pytest

import app as tracker
import database
import visitors

SITE = "https://demo.example.com"


@pytest.fixture
def new_visitor(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_FILE", str(tmp_path / "private.db"))
    monkeypatch.setattr(visitors, "FOLDER", tmp_path / "copies")
    monkeypatch.setitem(tracker.app.config, "DEMO", True)
    monkeypatch.setitem(tracker.app.config, "PUBLIC_HOST", "demo.example.com")
    return tracker.app.test_client


def add(web, note, **more):
    return web.post("/add", base_url=SITE, data={
        "amount": "5", "category": "Food", "date": date.today().isoformat(), "note": note}, **more)


def test_visitors_cannot_see_each_other(new_visitor):
    ann, ben = new_visitor(), new_visitor()
    ann.get("/", base_url=SITE)
    add(ann, "Secret snack")
    assert "Secret snack" in ann.get("/", base_url=SITE).text
    page = ben.get("/", base_url=SITE).text
    assert "Secret snack" not in page
    assert "Spotify" in page and "live demo" in page


def test_the_private_database_is_never_opened(new_visitor):
    web = new_visitor()
    web.get("/", base_url=SITE)
    add(web, "Snack")
    web.get("/export", base_url=SITE)
    assert not os.path.exists(database.DB_FILE)


@pytest.mark.parametrize("bad", ["../../finance", "", "x" * 32, "../" + "a" * 29])
def test_edited_cookies_are_replaced(new_visitor, bad):
    web = new_visitor()
    web.set_cookie("visitor", bad, domain="demo.example.com")
    web.get("/", base_url=SITE)
    new = web.get_cookie("visitor", domain="demo.example.com").value
    assert new != bad and visitors.is_valid(new)


def test_other_websites_and_bank_pages_are_blocked(new_visitor):
    web = new_visitor()
    assert web.get("/", base_url="https://evil.com").status_code == 403
    assert add(web, "x", headers={"Origin": "https://evil.com"}).status_code == 403
    assert add(web, "x", headers={"Origin": SITE}).status_code == 302
    for action in ("connect", "sync", "disconnect"):
        assert web.post(f"/bank/{action}", base_url=SITE).status_code == 403


def test_only_the_short_address_we_chose_is_trusted(new_visitor, monkeypatch):
    short = "https://getfinancetracker.vercel.app"
    web = new_visitor()
    assert add(web, "x", headers={"Origin": short}).status_code == 403
    monkeypatch.setitem(tracker.app.config, "SHORT_ADDRESS", short)
    assert add(web, "x", headers={"Origin": short}).status_code == 302
    assert add(web, "x", headers={"Origin": "https://other.vercel.app"}).status_code == 403


def test_health_check_makes_no_copy(new_visitor):
    assert new_visitor().get("/health").text == "ok"
    assert not visitors.FOLDER.exists()


def test_old_and_extra_copies_are_deleted(new_visitor, monkeypatch):
    monkeypatch.setattr(visitors, "MAX_VISITORS", 3)
    visitors.FOLDER.mkdir()
    old = visitors.FOLDER / f"visitor-{uuid.uuid4().hex}.db"
    old.touch()
    os.utime(old, (0, time.time() - visitors.KEEP_SECONDS - 60))
    for _ in range(5):
        new_visitor().get("/", base_url=SITE)
    assert not old.exists()
    assert len(list(visitors.FOLDER.glob("visitor-*.db"))) == 3


def test_a_full_copy_stops_accepting(new_visitor, monkeypatch):
    monkeypatch.setattr(visitors, "MAX_BYTES", 10)
    assert add(new_visitor(), "x").status_code == 403


@pytest.mark.parametrize("settings, address", [
    ({}, "getfinancetracker.vercel.app"),
    ({"VERCEL_ENV": "production", "VERCEL_URL": "x.vercel.app"}, "getfinancetracker.vercel.app"),
    ({"VERCEL_ENV": "preview", "VERCEL_URL": "x.vercel.app"}, "x.vercel.app"),
    ({"RENDER_EXTERNAL_HOSTNAME": "x.onrender.com"}, "x.onrender.com"),
])
def test_the_website_starts_in_demo_mode_at_the_right_address(settings, address):
    # wsgi.py changes the app's settings, so run it separately from the other tests.
    show = "import wsgi; print(wsgi.app.config['DEMO'], wsgi.app.config['PUBLIC_HOST'])"
    result = subprocess.run([sys.executable, "-c", show], env=settings, text=True,
                            capture_output=True, cwd=os.path.dirname(os.path.abspath(__file__)))
    assert result.stdout.split() == ["True", address], result.stderr


def test_the_website_installs_the_same_packages():
    folder = Path(__file__).parent
    project = tomllib.loads((folder / "pyproject.toml").read_text())["project"]
    assert project["dependencies"] == (folder / "requirements.txt").read_text().split()
