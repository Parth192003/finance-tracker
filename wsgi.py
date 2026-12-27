"""Starts the public demo website. The hosting service runs this, not you.
To use the app on your own computer, run app.py instead."""
import os
import time

# Servers run on UTC, where "today" changes at 7 or 8 pm Eastern. Use Eastern time.
os.environ["TZ"] = "EST5EDT,M3.2.0,M11.1.0"
time.tzset()

from app import app  # noqa: E402  (the time zone has to be set first)


def public_host():
    """The one web address this copy of the site should answer to."""
    if os.environ.get("VERCEL_ENV") == "preview":
        return os.environ["VERCEL_URL"]  # a private test copy of a new version
    return os.environ.get("RENDER_EXTERNAL_HOSTNAME", "getfinancetracker.vercel.app")


app.config["DEMO"] = True
app.config["PUBLIC_HOST"] = public_host()
app.config["SHORT_ADDRESS"] = os.environ.get("SHORT_ADDRESS")
