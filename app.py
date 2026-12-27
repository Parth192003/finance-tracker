"""Finance Tracker: a small web app for personal use.

Run it with:  python app.py
Then open:    http://127.0.0.1:5001
Try it with made-up data:  python app.py --demo
"""
import csv
import io
import sys
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Flask, Response, abort, g, redirect, render_template, request, url_for

import bank
import database
import demo
import insights
import visitors

# Change these to match what you really spend money on.
EXPENSE_CATEGORIES = ["Food", "Gas", "Shopping",
                      "Subscriptions", "School", "Fun", "Other"]
INCOME_CATEGORIES = ["Job", "Family", "Other income"]
# Moving money between your own accounts. Not counted as income or spending.
TRANSFER = "Transfer"

app = Flask(__name__)
app.config["DEMO"] = False
app.config["PUBLIC_HOST"] = None  # wsgi.py sets this for the public demo website
app.config["SHORT_ADDRESS"] = None  # A second address that passes visitors to the demo
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024  # No form here needs more than 16 KB


@app.before_request
def only_this_app():
    """Stop other websites you visit from reading or changing your data."""
    if request.path == "/health":
        return
    public = app.config["PUBLIC_HOST"]
    if request.host not in ((public,) if public else ("127.0.0.1:5001", "localhost:5001")):
        abort(403)
    origin = request.headers.get("Origin")
    here = f"{'https' if public else 'http'}://{request.host}"
    if request.method == "POST" and origin and origin not in (here, app.config["SHORT_ADDRESS"]):
        abort(403)
    if app.config["DEMO"] and request.path.startswith("/bank/"):
        abort(403)  # Demo mode must never touch your real bank link.


@app.before_request
def use_own_copy():
    """On the public demo, switch to this visitor's private copy of the data."""
    if not app.config["PUBLIC_HOST"] or request.path == "/health" or request.endpoint == "static":
        return
    visitor = request.cookies.get("visitor")
    if not visitors.is_valid(visitor):
        visitor = uuid.uuid4().hex
    g.visitor = visitor
    visitors.open_copy(visitor, date.today())
    if request.method == "POST" and visitors.is_full(visitor):
        abort(403)


@app.after_request
def remember_visitor(response):
    if "visitor" in g:
        response.set_cookie("visitor", g.visitor, max_age=visitors.KEEP_SECONDS,
                            secure=True, httponly=True, samesite="Lax")
        response.headers["Cache-Control"] = "private, no-store"
    return response


@app.teardown_request
def forget_file(problem):
    database.visitor_file.set(None)


@app.get("/health")
def health():
    """The hosting service opens this to check that the site is up."""
    return "ok"


@app.template_filter("money")
def money(cents):
    """Show 1250 as $12.50. Used in the HTML like {{ cents | money }}."""
    sign = "-" if cents < 0 else ""
    return f"{sign}${abs(cents) / 100:,.2f}"


def to_cents(text):
    """Turn typed text like '12.50' into 1250. Raise ValueError if it's bad."""
    try:
        amount = Decimal(text.replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        raise ValueError("Type the amount as a number, like 12.50.")
    if not amount.is_finite() or amount < 0 or amount > 1_000_000:
        raise ValueError("The amount must be between 0 and 1,000,000.")
    return int((amount * 100).to_integral_value(rounding="ROUND_HALF_UP"))


def pick_month(text):
    """Use the month from the web address, or this month if it's missing."""
    try:
        return datetime.strptime(text or "", "%Y-%m").strftime("%Y-%m")
    except ValueError:
        return date.today().strftime("%Y-%m")


def build_budget_rows(spending, budgets):
    """Compare what was spent with the budget for each category."""
    rows = []
    for category in sorted(set(spending) | set(budgets)):
        spent, budget = spending.get(category, 0), budgets.get(category)
        rows.append({
            "category": category,
            "spent": spent,
            "budget": budget,
            "over": budget is not None and spent > budget,
        })
    rows.sort(key=lambda row: row["spent"], reverse=True)
    # The longest bar is the biggest number on the chart.
    biggest = max([max(r["spent"], r["budget"] or 0)
                  for r in rows], default=0) or 1
    for row in rows:
        row["width"] = round(row["spent"] / biggest * 100, 1)
        row["budget_at"] = round((row["budget"] or 0) / biggest * 100, 1)
    return rows


def try_sync():
    """Sync with the bank and return a message for the page."""
    try:
        added, warnings = bank.sync()
    except bank.BankError as problem:
        return str(problem)
    return " ".join([f"Bank synced. New transactions: {added}."] + warnings)


def month_before(month):
    first_day = datetime.strptime(month, "%Y-%m")
    return (first_day - timedelta(days=1)).strftime("%Y-%m")


def month_name(month):
    return datetime.strptime(month, "%Y-%m").strftime("%B %Y")


def get_totals(month):
    """Return (money in, money spent) for one month."""
    for row in database.get_monthly_totals(month, 1):
        if row["month"] == month:
            return row["income"], row["spent"]
    return 0, 0


@app.get("/")
def home():
    message = request.args.get("message")
    if not app.config["DEMO"] and bank.sync_is_due():
        message = try_sync()
    month = pick_month(request.args.get("month"))
    transactions = database.get_transactions(month)
    everything = database.get_transactions()
    today = date.today()
    is_this_month = month == today.isoformat()[:7]
    income, spent = get_totals(month)
    # Last month's report shows up until you open it.
    last_month = month_before(today.strftime("%Y-%m"))
    new_report = any(get_totals(last_month)) and database.get_setting(
        "report_seen") != last_month
    months = database.get_monthly_totals(month)
    tallest = max([max(m["income"], m["spent"])
                  for m in months], default=0) or 1
    return render_template(
        "index.html", month=month, month_name=month_name(month), today=today.isoformat(),
        transactions=transactions, income=income, spent=spent,
        rows=build_budget_rows(database.get_spending_by_category(month),
                               database.get_budgets()),
        months=months, tallest=tallest, error=request.args.get("error"),
        message=message, demo=app.config["DEMO"], public=app.config["PUBLIC_HOST"],
        projected=insights.project_month(
            everything, today) if is_this_month else None,
        recurring=insights.find_recurring(everything, today),
        unusual=insights.find_unusual(everything, month),
        connected=not app.config["DEMO"] and bank.is_connected(), transfer=TRANSFER,
        last_month=last_month, last_month_name=month_name(last_month), new_report=new_report,
        expense_categories=EXPENSE_CATEGORIES, income_categories=INCOME_CATEGORIES)


@app.post("/add")
def add():
    form = request.form
    category = form.get("category", "")
    try:
        cents = to_cents(form.get("amount", ""))
        if cents == 0:
            raise ValueError("The amount must be more than 0.")
        if category not in EXPENSE_CATEGORIES + INCOME_CATEGORIES:
            raise ValueError("Pick a category from the list.")
        try:
            day = date.fromisoformat(form.get("date", "")).isoformat()
        except ValueError:
            raise ValueError("Pick a date.")
    except ValueError as problem:
        return redirect(url_for("home", month=form.get("month"), error=str(problem)))
    kind = "income" if category in INCOME_CATEGORIES else "expense"
    database.add_transaction(day, kind, category, form.get(
        "note", "").strip()[:100], cents)
    return redirect(url_for("home", month=day[:7]))


@app.post("/delete/<int:transaction_id>")
def delete(transaction_id):
    database.delete_transaction(transaction_id)
    return redirect(url_for("home", month=request.form.get("month")))


@app.post("/category/<int:transaction_id>")
def category(transaction_id):
    choice = request.form.get("category")
    if choice in EXPENSE_CATEGORIES + INCOME_CATEGORIES + [TRANSFER]:
        database.change_category(transaction_id, choice)
    return redirect(url_for("home", month=request.form.get("month")))


@app.get("/report/<month>")
def report(month):
    """A summary of one month compared with the month before it."""
    month = pick_month(month)
    if month == month_before(date.today().strftime("%Y-%m")):
        database.set_setting("report_seen", month)
    income, spent = get_totals(month)
    old_spent = get_totals(month_before(month))[1]
    before = database.get_spending_by_category(month_before(month))
    rows = build_budget_rows(
        database.get_spending_by_category(month), database.get_budgets())
    for row in rows:
        row["change"] = row["spent"] - before.get(row["category"], 0)
    return render_template("report.html", month=month, name=month_name(month),
                           before_name=month_name(month_before(month)), income=income,
                           spent=spent, old_spent=old_spent, rows=rows,
                           transactions=database.get_transactions(month))


@app.post("/bank/connect")
def bank_connect():
    try:
        bank.connect(request.form.get("token", ""))
    except bank.BankError as problem:
        return redirect(url_for("home", error=str(problem)))
    return redirect(url_for("home", message=try_sync()))


@app.post("/bank/sync")
def bank_sync():
    return redirect(url_for("home", message=try_sync() if bank.is_connected() else None))


@app.post("/bank/disconnect")
def bank_disconnect():
    bank.disconnect()
    return redirect(url_for("home", message="Bank disconnected here. To fully shut off access, "
                                            "also remove this app on SimpleFIN's website."))


@app.post("/budget")
def budget():
    month, category = request.form.get(
        "month"), request.form.get("category", "")
    try:
        if category not in EXPENSE_CATEGORIES:
            raise ValueError("Pick a category from the list.")
        database.set_budget(category, to_cents(request.form.get("amount", "")))
    except ValueError as problem:
        return redirect(url_for("home", month=month, error=str(problem)))
    return redirect(url_for("home", month=month))


def safe_for_excel(text):
    """Excel runs text starting with = + - @ as a formula. A quote stops that."""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@app.get("/export")
def export():
    """Download every transaction as a CSV file that opens in Excel."""
    file = io.StringIO()
    writer = csv.writer(file)
    writer.writerow(["date", "type", "category", "note", "amount"])
    for t in database.get_transactions():
        writer.writerow([t["date"], t["kind"], t["category"], safe_for_excel(t["note"]),
                         f"{t['cents'] / 100:.2f}"])
    return Response(file.getvalue(), mimetype="text/csv", headers={
        "Content-Disposition": "attachment; filename=transactions.csv"})


if __name__ == "__main__":
    if "--demo" in sys.argv:
        app.config["DEMO"] = True
        database.DB_FILE = demo.DEMO_FILE
        demo.fill(date.today())
    else:
        database.create_tables()
    app.run(port=5001)
