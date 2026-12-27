"""Starts the public demo website. The hosting service runs this, not you.
To use the app on your own computer, run app.py instead."""
import os

from app import app

app.config["DEMO"] = True
app.config["PUBLIC_HOST"] = os.environ["RENDER_EXTERNAL_HOSTNAME"]
app.config["SHORT_ADDRESS"] = os.environ.get("SHORT_ADDRESS")
