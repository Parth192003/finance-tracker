"""Connects to your bank through SimpleFIN (https://beta-bridge.simplefin.org).

This is read-only. You log in to your bank on SimpleFIN's website, never here,
and this app gets a private link that can see transactions but not move money.
"""
import base64
import binascii
import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import requests

import database

ACCESS_FILE = Path("bank_access.txt")  # Secret! Never share or upload this.
MAX_DAYS = 89        # SimpleFIN allows up to 90 days in one request
OVERLAP_DAYS = 10    # Look back a little, because banks post some things late

# If the bank's description contains the word, use that category.
# Add the places you go. The first match wins.
RULES = [
    ("transfer", "Transfer"), ("credit card payment", "Transfer"), ("payment thank you", "Transfer"),
    ("payroll", "Job"), ("direct dep", "Job"),
    ("zelle from", "Family"),
    ("netflix", "Subscriptions"), ("spotify", "Subscriptions"), ("apple.com/bill", "Subscriptions"),
    ("shell", "Gas"), ("exxon", "Gas"), ("mobil", "Gas"), ("sunoco", "Gas"),
    ("dunkin", "Food"), ("starbucks", "Food"), ("chipotle", "Food"), ("doordash", "Food"),
    ("mcdonald", "Food"), ("stop & shop", "Food"),
    ("amazon", "Shopping"), ("target", "Shopping"), ("walmart", "Shopping"),
    ("uconn", "School"),
]
SPENDING = {"Food", "Gas", "Shopping", "Subscriptions", "School"}


class BankError(Exception):
    """A problem we can explain to the person using the app."""


def is_connected():
    return ACCESS_FILE.exists()


def is_simplefin(url):
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and (host == "simplefin.org" or host.endswith(".simplefin.org"))


def connect(setup_token):
    """Trade the one-time setup token for a private access link and save it."""
    try:
        claim_url = base64.b64decode("".join(setup_token.split()), validate=True).decode()
        valid = is_simplefin(claim_url)
    except (binascii.Error, ValueError):
        valid = False
    if not valid:
        raise BankError("That isn't a SimpleFIN setup token. Copy the whole thing and try again.")
    try:
        reply = requests.post(claim_url, timeout=30)
    except requests.RequestException:
        raise BankError("Couldn't reach SimpleFIN. Check your internet and try again.")
    if reply.status_code == 403:
        raise BankError("That token was already used or isn't valid. If you didn't use it, "
                        "disable it on SimpleFIN, then make a new one.")
    access_url = reply.text.strip()
    if not reply.ok or not is_simplefin(access_url):
        raise BankError("SimpleFIN didn't accept the connection. Try again later.")
    # 0o600 means only your user account on this computer can open the file.
    ACCESS_FILE.unlink(missing_ok=True)
    with os.fdopen(os.open(ACCESS_FILE, os.O_WRONLY | os.O_CREAT, 0o600), "w") as file:
        file.write(access_url)
    database.set_setting("last_good_sync", "")


def disconnect():
    ACCESS_FILE.unlink(missing_ok=True)


def guess_category(description, cents):
    text = description.lower()
    for word, category in RULES:
        # A deposit can't be "Food", and a payment can't be "Job".
        if word in text and (category == "Transfer" or (category in SPENDING) == (cents < 0)):
            return category
    return "Other" if cents < 0 else "Other income"


def download(start, end):
    """Ask SimpleFIN for every account's transactions between two dates."""
    # The link looks like https://user:password@host/path. Take the login out
    # of it so it can't show up in an error message.
    parts = urlsplit(ACCESS_FILE.read_text().strip())
    host = parts.hostname + (f":{parts.port}" if parts.port else "")
    try:
        reply = requests.get(
            f"https://{host}{parts.path}/accounts", auth=(parts.username, parts.password),
            params={"version": 2, "start-date": int(start.timestamp()),
                    "end-date": int(end.timestamp())}, timeout=60)
    except requests.RequestException:
        raise BankError("Couldn't reach SimpleFIN. Check your internet and try again.")
    if reply.status_code == 402:
        raise BankError("SimpleFIN says your subscription needs payment.")
    if reply.status_code == 403:
        raise BankError("SimpleFIN refused access. Disconnect here, then connect with a new token.")
    if not reply.ok:
        raise BankError("SimpleFIN had a problem. Try again later.")
    try:
        return reply.json()
    except ValueError:
        raise BankError("SimpleFIN sent something this app couldn't read. Try again later.")


def save_transactions(data):
    """Save new transactions and return how many there were."""
    added = 0
    for account in data.get("accounts", []):
        if account.get("currency", "USD") != "USD":
            continue  # This app only adds up dollars.
        for t in account.get("transactions", []):
            cents = int((Decimal(t["amount"]) * 100).to_integral_value(rounding="ROUND_HALF_UP"))
            if t.get("pending") or not t["posted"] or cents == 0:
                continue  # Wait until the bank finishes it.
            day = datetime.fromtimestamp(t["posted"], timezone.utc).date().isoformat()
            # This ID is how we avoid saving the same transaction twice.
            bank_id = "|".join([account.get("conn_id", ""), account["id"], t["id"]])
            added += database.add_bank_transaction(
                bank_id, day, "income" if cents > 0 else "expense",
                guess_category(t["description"], cents), t["description"][:100], abs(cents))
    return added


def sync():
    """Get everything new. Returns (how many were added, list of warnings)."""
    now = datetime.now(timezone.utc)
    database.set_setting("last_try", now.isoformat())
    last = database.get_setting("last_good_sync")
    start = now - timedelta(days=MAX_DAYS)
    if last:
        start = datetime.fromisoformat(last) - timedelta(days=OVERLAP_DAYS)
    added, warnings = 0, []
    while start < now:
        end = min(start + timedelta(days=MAX_DAYS), now + timedelta(days=1))
        data = download(start, end)
        added += save_transactions(data)
        problems = [e["msg"] for e in data.get("errlist", [])] or data.get("errors", [])
        warnings += [p for p in problems if p not in warnings]
        start = end
    if not warnings:  # If a bank had a problem, look back that far again next time.
        database.set_setting("last_good_sync", now.isoformat())
    return added, warnings


def sync_is_due():
    """Once every 12 hours is plenty. SimpleFIN limits requests per day."""
    last = database.get_setting("last_try")
    return is_connected() and (
        not last or datetime.now(timezone.utc) - datetime.fromisoformat(last) > timedelta(hours=12))
