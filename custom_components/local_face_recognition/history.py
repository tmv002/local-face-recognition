"""Per-entry private history. All disk and image work runs outside the HA loop."""
import base64
from contextlib import closing, contextmanager
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import threading
import time

from PIL import ImageDraw, ImageFont
if __package__:
    from .frames import load_image
else:
    from frames import load_image

FLAGS = ("history_enabled", "save_recognized", "save_unknown", "save_empty")
LIMITS = {"history_days": (90, 365), "photo_days": (7, 365), "photo_mib": (1024, 10240)}
COLORS = {"known": "#2694ff", "well_known": "#00c483", "unknown": "#ff942b"}
DAY = 86400
RESERVE = 128 * 1024**2


def policy(data):
    values = {key: data.get(key) is True for key in FLAGS}
    for key, (default, maximum) in LIMITS.items():
        value = data.get(key, default)
        values[key] = int(value) if type(value) in (float, int) and 1 <= value <= maximum else default
    return values


def allowed(flags, status, unknown):
    if not flags["history_enabled"]:
        return False
    if status == "recognized":
        return flags["save_recognized"] and (not unknown or flags["save_unknown"])
    if status == "unknown":
        return flags["save_unknown"]
    return status == "nofaces" and flags["save_empty"]


def metadata(result, reply, options, trigger):
    fields = ("correlation_id", "request_id", "frame_id", "series_id", "observed_at",
              "source", "status", "elapsed_ms", "width", "height", "faces_count",
              "unknown_count", "reason")
    row = {key: result.get(key) for key in fields}
    row["trigger"] = trigger
    row["settings"] = {k: options.get(k) for k in
                       ("threshold", "margin", "mode", "detector_side", "roi", "engine_mode")}
    row["faces"] = []
    if reply and row["status"] in ("recognized", "unknown"):
        people = {m["person_id"]: m for m in result["matches"]}
        for face in reply.faces:
            match = people.get(str(face.person_id), {})
            first, second = face.ranking
            row["faces"].append(dict(observation_id=str(face.observation_id),
                box=list(face.bbox), person_id=match.get("person_id"),
                category=match.get("category_id", "unknown"), first=first, second=second,
                gap=None if second is None else round(first - second, 6), reason=face.reason))
    return row


def annotate(content, row):
    with load_image(content) as image:
        if image.size != (row["width"], row["height"]):
            raise ValueError("dimensions")
        image.info.clear()
        draw = ImageDraw.Draw(image)
        size = max(12, min(42, image.width // 45))
        font = ImageFont.load_default(size=size)
        for index, face in enumerate(row["faces"], 1):
            x, y, right, bottom = face["box"]
            color = COLORS[face["category"]]
            draw.rectangle((x, y, right-1, bottom-1), outline=color, width=max(2, size//6))
            label = f"{index} {face['category'].replace('_', ' ')}"
            if face["first"] is not None:
                label += f" {face['first']:.3f}"
            left = max(0, min(x, image.width - int(draw.textlength(label, font=font)) - 6))
            top = y-size-8 if y >= size+8 else min(bottom, max(0, image.height-size-8))
            draw.rectangle((left, top, left+draw.textlength(label, font=font)+5, top+size+6),
                           fill="#101820")
            draw.text((left+2, top+1), label, fill=color, font=font)
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=90)
        return buffer.getvalue()


class History:
    def __init__(self, folder, entry_id, options):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", entry_id):
            raise ValueError("entry")
        self.path = Path(folder) / (entry_id + ".sqlite")
        self.flags = policy(options)
        self.lock = threading.Lock()

    @contextmanager
    def db(self):
        parent = self.path.parent
        parent.mkdir(mode=0o700, exist_ok=True)
        if parent.is_symlink() or parent.stat().st_mode & 0o077:
            raise ValueError("private directory")
        for suffix in ("", "-journal", "-wal", "-shm"):
            if Path(str(self.path)+suffix).is_symlink():
                raise ValueError("link")
        if not self.path.exists():
            os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("PRAGMA auto_vacuum=FULL")
            db.execute("""CREATE TABLE IF NOT EXISTS scans (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, uid TEXT UNIQUE NOT NULL,
                ts REAL NOT NULL, status TEXT NOT NULL, unknowns INTEGER NOT NULL,
                payload TEXT NOT NULL, jpeg BLOB)""")
            db.execute("CREATE INDEX IF NOT EXISTS age ON scans(ts)")
            yield db

    def prune(self, db, now):
        p = self.flags
        db.execute("DELETE FROM scans WHERE ts<=?", (now-p["history_days"]*DAY,))
        db.execute("""UPDATE scans SET jpeg=NULL WHERE jpeg IS NOT NULL AND
            (ts<=? OR (status='recognized' AND NOT ?) OR (unknowns>0 AND NOT ?)
             OR (status='nofaces' AND NOT ?))""",
            (now-p["photo_days"]*DAY, p["save_recognized"], p["save_unknown"], p["save_empty"]))
        budget = p["photo_mib"] * 1024**2
        total = db.execute("SELECT coalesce(sum(length(jpeg)),0) FROM scans").fetchone()[0]
        if total > budget:
            for seq, size in db.execute(
                    "SELECT seq,length(jpeg) FROM scans WHERE jpeg IS NOT NULL ORDER BY seq").fetchall():
                db.execute("UPDATE scans SET jpeg=NULL WHERE seq=?", (seq,))
                total -= size
                if total <= budget:
                    break

    def cleanup(self):
        if not self.flags["history_enabled"]:
            self.clear()
        elif self.path.exists():
            with self.lock, self.db() as db:
                self.prune(db, time.time())

    def clear(self):
        with self.lock:
            if self.path.parent.is_symlink():
                raise ValueError("link")
            for suffix in ("", "-journal", "-wal", "-shm"):
                Path(str(self.path)+suffix).unlink(missing_ok=True)

    def write(self, row, content):
        if not self.flags["history_enabled"]:
            return
        with self.lock, self.db() as db:
            now = time.time()
            self.prune(db, now)
            jpeg = None
            if content and allowed(self.flags, row["status"], row["unknown_count"]):
                try:
                    jpeg = annotate(content, row)
                    if (len(jpeg) > self.flags["photo_mib"] * 1024**2 or
                            shutil.disk_usage(self.path.parent).free < RESERVE + len(jpeg)*3):
                        jpeg = None
                        row["photo_error"] = "storage_limit"
                except Exception:
                    row["photo_error"] = "encoding_failed"
            db.execute("""INSERT INTO scans(uid,ts,status,unknowns,payload,jpeg)
                          VALUES(?,?,?,?,?,?) ON CONFLICT(uid) DO NOTHING""",
                       (row["correlation_id"], now, row["status"], row["unknown_count"],
                        json.dumps(row, allow_nan=False), jpeg))
            if jpeg:
                self.prune(db, now)

    def read(self, uid=None, before=None):
        with self.lock, self.db() as db:
            self.prune(db, time.time())
            if uid is not None:
                value = db.execute("SELECT jpeg FROM scans WHERE uid=?", (uid,)).fetchone()
                return {"jpeg": base64.b64encode(value[0]).decode() if value and value[0] else None}
            rows = db.execute("""SELECT seq,payload,jpeg IS NOT NULL FROM scans
                WHERE seq<? ORDER BY seq DESC LIMIT 25""", (before or 2**63-1,))
            return {"rows": [dict(json.loads(data), seq=seq, photo=bool(photo))
                             for seq, data, photo in rows],
                    "photo_bytes": db.execute(
                        "SELECT coalesce(sum(length(jpeg)),0) FROM scans").fetchone()[0]}
