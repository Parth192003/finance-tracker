"""Everything that reads or writes the SQLite database lives here.

Money is stored as whole cents (1250 = $12.50) because decimals like 0.1
are not exact in Python and would slowly make the totals wrong.
"""
import sqlite3
from contextvars import ContextVar

DB_FILE = "finance.db"
# Only the public demo sets this, to give each visitor their own file.
visitor_file = ContextVar("visitor_file", default=None)


def connect():
    db = sqlite3.connect(visitor_file.get() or DB_FILE)
    db.row_factory = sqlite3.Row  # lets us write row["amount"]
    return db


def create_tables():
    db = connect()
    db.executescript("""
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY,
            date TEXT NOT NULL,          -- like 2026-12-26
            kind TEXT NOT NULL,          -- 'expense' or 'income'
            category TEXT NOT NULL,
            note TEXT NOT NULL,
            cents INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS budgets (
            category TEXT PRIMARY KEY,
            cents INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
    """)
    # Add the bank columns if this database was made before bank sync existed.
    columns = [row["name"] for row in db.execute("PRAGMA table_info(transactions)")]
    if "bank_id" not in columns:
        db.execute("ALTER TABLE transactions ADD COLUMN bank_id TEXT")
        db.execute("ALTER TABLE transactions ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_bank_id ON transactions (bank_id)")
    db.commit()
    db.close()


def run(sql, values=()):
    """Run a command that changes data. The ? marks in the SQL keep typed
    text separate from the command, which prevents SQL injection."""
    db = connect()
    changed = db.execute(sql, values).rowcount
    db.commit()
    db.close()
    return changed


def fetch(sql, values=()):
    """Run a question (SELECT) and return the rows."""
    db = connect()
    rows = db.execute(sql, values).fetchall()
    db.close()
    return rows


def add_transaction(date, kind, category, note, cents):
    run("INSERT INTO transactions (date, kind, category, note, cents) "
        "VALUES (?, ?, ?, ?, ?)", (date, kind, category, note, cents))


def add_bank_transaction(bank_id, date, kind, category, note, cents):
    """Returns 1 if it was new, or 0 if we already had it."""
    return run("INSERT OR IGNORE INTO transactions (bank_id, date, kind, category, note, cents) "
               "VALUES (?, ?, ?, ?, ?, ?)", (bank_id, date, kind, category, note, cents))


def delete_transaction(transaction_id):
    """Bank transactions are hidden instead, or the next sync would add them back."""
    run("UPDATE transactions SET hidden = 1 WHERE id = ? AND bank_id IS NOT NULL", (transaction_id,))
    run("DELETE FROM transactions WHERE id = ? AND bank_id IS NULL", (transaction_id,))


def change_category(transaction_id, category):
    run("UPDATE transactions SET category = ? WHERE id = ?", (category, transaction_id))


def get_setting(name):
    rows = fetch("SELECT value FROM settings WHERE name = ?", (name,))
    return rows[0]["value"] if rows else ""


def set_setting(name, value):
    run("INSERT OR REPLACE INTO settings VALUES (?, ?)", (name, value))


def set_budget(category, cents):
    """Save a monthly budget. Setting it to 0 removes it."""
    if cents == 0:
        run("DELETE FROM budgets WHERE category = ?", (category,))
    else:
        run("INSERT OR REPLACE INTO budgets VALUES (?, ?)", (category, cents))


def get_transactions(month=None):
    """Return one month (like '2026-12'), or everything if month is None."""
    if month is None:
        return fetch("SELECT * FROM transactions WHERE hidden = 0 ORDER BY date, id")
    return fetch("SELECT * FROM transactions WHERE hidden = 0 AND substr(date, 1, 7) = ? "
                 "ORDER BY date DESC, id DESC", (month,))


def get_budgets():
    return {row["category"]: row["cents"] for row in fetch("SELECT * FROM budgets")}


def get_spending_by_category(month):
    rows = fetch("SELECT category, SUM(cents) AS total FROM transactions "
                 "WHERE kind = 'expense' AND category != 'Transfer' "
                 "AND hidden = 0 AND substr(date, 1, 7) = ? GROUP BY category", (month,))
    return {row["category"]: row["total"] for row in rows}


def get_monthly_totals(month, how_many=6):
    """Income and spending for the latest months that have data."""
    rows = fetch("""
        SELECT substr(date, 1, 7) AS month,
               SUM(CASE WHEN kind = 'income' THEN cents ELSE 0 END) AS income,
               SUM(CASE WHEN kind = 'expense' THEN cents ELSE 0 END) AS spent
        FROM transactions
        WHERE hidden = 0 AND category != 'Transfer' AND substr(date, 1, 7) <= ?
        GROUP BY month ORDER BY month DESC LIMIT ?""", (month, how_many))
    return rows[::-1]  # oldest first, so the chart reads left to right
