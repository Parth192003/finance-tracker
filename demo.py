"""Made-up data for demo mode, so you can show the app without showing your
real money. It uses its own file (demo.db) and never opens finance.db."""
import random
from datetime import date

import database

DEMO_FILE = "demo.db"
MONTHS = 6

# store, category, purchases per month, lowest and highest price in cents
STORES = [
    ("Chipotle", "Food", 3, 1100, 1700), ("Dunkin", "Food", 5, 400, 900),
    ("Stop & Shop", "Food", 3, 2200, 4800), ("Shell", "Gas", 3, 2800, 4400),
    ("Amazon", "Shopping", 2, 1200, 4500), ("Target", "Shopping", 1, 1500, 4000),
    ("Campus bookstore", "School", 1, 1500, 6000), ("Movie night", "Fun", 2, 1400, 3200),
]
# store, category, day of the month, price in cents
MONTHLY = [("Spotify", "Subscriptions", 3, 599), ("Netflix", "Subscriptions", 11, 799),
           ("Gym membership", "Other", 7, 2500)]
BUDGETS = {"Food": 20000, "Gas": 12000, "Shopping": 10000, "Fun": 6000}


def months_ending(today):
    """The first day of each of the last few months, oldest first."""
    count = today.year * 12 + today.month - 1
    return [date(n // 12, n % 12 + 1, 1) for n in range(count - MONTHS + 1, count + 1)]


def fill(today):
    """Empty the current database and fill it with the same fake data each time."""
    database.create_tables()
    for table in ("transactions", "budgets", "settings"):
        database.run(f"DELETE FROM {table}")
    pick = random.Random(7)  # a fixed seed makes the "random" data repeatable

    def add(day, kind, category, note, cents):
        if day <= today:
            database.add_transaction(day.isoformat(), kind, category, note, cents)

    for first in months_ending(today):
        for payday in (4, 18):
            add(first.replace(day=payday), "income", "Job", "Paycheck", pick.randint(52000, 68000))
        for note, category, day, cents in MONTHLY:
            add(first.replace(day=day), "expense", category, note, cents)
        for note, category, times, low, high in STORES:
            for _ in range(times):
                add(first.replace(day=pick.randint(1, 28)), "expense", category, note,
                    pick.randint(low, high))
    add(today, "expense", "Shopping", "New headphones", 14999)
    for category, cents in BUDGETS.items():
        database.set_budget(category, cents)
