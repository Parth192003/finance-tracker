"""For the public demo website only. Gives every visitor a private copy of the
made-up data, so nobody can see what another visitor typed."""
import os
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import database
import demo

FOLDER = Path(tempfile.gettempdir(), "finance-tracker-demo")
KEEP_SECONDS = 2 * 60 * 60   # Forget visitors who have been gone this long
MAX_VISITORS = 200           # ...and never keep more copies than this
MAX_BYTES = 1_000_000        # Stop one visitor from filling up the disk


def is_valid(visitor_id):
    """The ID comes from a cookie, which anyone can edit, and it becomes part of
    a file name. Only accept the exact format we make ourselves."""
    try:
        return uuid.UUID(visitor_id).hex == visitor_id
    except (ValueError, TypeError, AttributeError):
        return False


def starting_data(today):
    """The untouched demo data. It's made once a day, then copied."""
    start = FOLDER / f"start-{today.isoformat()}.db"
    if not start.exists():
        # Finish the file under another name first, so nobody copies half of it.
        unfinished = FOLDER / f"new-{uuid.uuid4().hex}.db"
        database.visitor_file.set(str(unfinished))
        demo.fill(today)
        os.replace(unfinished, start)
    return start


def clean_up():
    """Delete copies that are old, or the oldest ones if there are too many."""
    copies = sorted(FOLDER.glob("visitor-*.db"), key=lambda f: f.stat().st_mtime, reverse=True)
    for number, file in enumerate(copies, start=1):
        if number >= MAX_VISITORS or time.time() - file.stat().st_mtime > KEEP_SECONDS:
            file.unlink(missing_ok=True)


def open_copy(visitor_id, today):
    """Use this visitor's own database for the rest of the request."""
    FOLDER.mkdir(exist_ok=True)
    mine = FOLDER / f"visitor-{visitor_id}.db"
    if not mine.exists():
        clean_up()
        shutil.copyfile(starting_data(today), mine)
    os.utime(mine)  # mark it as recently used
    database.visitor_file.set(str(mine))


def is_full(visitor_id):
    return (FOLDER / f"visitor-{visitor_id}.db").stat().st_size > MAX_BYTES
