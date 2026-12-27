# Finance Tracker

A web app that tracks income, spending, and monthly budgets, and points out
things worth a look. Built with Python, Flask, SQLite, and HTML/CSS.

**[Try the live demo](https://parth-finance-tracker.onrender.com)** with made-up data.
The first load can take about a minute, because the free host sleeps when nobody is using it.

With your own data, the app runs only on your computer.

![The main page in demo mode](docs/screenshot.jpg)

- **Budgets and reports:** spending by category, compared with your budget and last month.
- **Insights:** finds monthly subscriptions, flags unusually big purchases, and estimates
  the month's total spending.
- **Bank sync (optional):** brings in transactions, read-only, through SimpleFIN.
- **Demo mode:** shows the whole app with made-up data.

## Run it in VS Code

1. Open this folder in VS Code and open the terminal (Terminal > New Terminal).
2. Set it up once: `python3 -m venv .venv`, then
   `.venv/bin/python -m pip install -r requirements-dev.txt`
3. Open Run and Debug, pick "Demo (made-up data)" or "Finance Tracker (my data)",
   and press F5.
4. Open http://127.0.0.1:5001 in your browser.

Without VS Code: `.venv/bin/python app.py --demo`, or leave off `--demo` to use your own data.
On Windows, use `python` to make the environment and `.venv\Scripts\python` after that.

## Run the tests

`.venv/bin/python -m pytest`. GitHub also runs them on every push.

## Connect your bank (optional)

SimpleFIN is a separate paid service. Check its price before you sign up.

1. Make an account at https://beta-bridge.simplefin.org and connect your bank there.
2. Create a new app connection and copy the setup token. It works only once.
3. Paste it into "Bank connection" in this app.

The app syncs when you open it, up to once every 12 hours. The first sync asks
for about 89 days of history. Never share the setup token or `bank_access.txt`.

If you typed a purchase in by hand and the bank also sends it, delete one copy.
Mark moves between your own accounts, like credit card payments, as "Transfer"
so they are not counted twice. Add your usual stores to `RULES` in `bank.py`.

## How it works

- `app.py`: gets what you type, checks it, and decides what page to show.
- `database.py`: saves and reads everything with SQL.
- `insights.py`: finds subscriptions, unusual purchases, and the monthly estimate.
- `bank.py`: gets new transactions from the bank and guesses the category.
- `demo.py`: makes the data for demo mode, in its own file (`demo.db`).
- `visitors.py`, `wsgi.py`, `render.yaml`: run the public demo website. Each visitor gets
  their own copy of the made-up data, and it never opens `finance.db`.
- `vercel/`: gives the demo a shorter address by passing visitors through to Render.
- `templates/`: the main page and the monthly report. `static/style.css`: how it looks.
- `test_app.py`, `test_insights.py` and `test_public_demo.py`: check that everything works.

A few choices worth knowing:

- Money is stored as whole cents, because decimals like 0.1 aren't exact in Python.
- "Unusual" means at least 2.5 times the median and $20 more than it. The median is used
  because one huge purchase would throw off an average.
- A store you visit often is compared with itself, so groceries aren't judged against coffee.

Your data is in `finance.db`, and your bank link is in `bank_access.txt`.
Both are listed in `.gitignore`, so Git won't upload them to GitHub.
