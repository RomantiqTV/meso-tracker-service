"""Uploads the browser tracker's reader files into the database.   DATABASE_URL=... python scripts/publish_web.py <folder holding the files>"""
import os
import sys

import psycopg

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import repo  # noqa: E402

FILES = ("reader.wasm", "core.json", "hud.json", "ocr_rec.onnx", "icons.json", "categories.json")      # = app.web.FILES


def main(folder, dsn):
    blobs = {n: open(os.path.join(folder, n), "rb").read() for n in FILES}           # read everything first: a missing file uploads nothing
    with psycopg.connect(dsn) as conn:
        cur = conn.cursor()
        for name, data in blobs.items():
            repo.put_web_file(cur, name, data)
            print("uploaded %-14s %7d bytes" % (name, len(data)))
        conn.commit()


if __name__ == "__main__":
    main(sys.argv[1], os.environ["DATABASE_URL"])
