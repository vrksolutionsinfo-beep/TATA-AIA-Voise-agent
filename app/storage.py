import csv
import json
import hashlib
import hmac
import os
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from .config import CFG
from .dialogue import callback_time


class Repository:
    def __init__(self, directory=None):
        folder = Path(
            directory
            or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "DurgaLocal"
        )
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = folder / "leads.sqlite"
        with closing(self.connect()) as db, db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS leads(candidate_id TEXT PRIMARY KEY, full_name TEXT,mobile_number TEXT,mobile_confirmed INTEGER,city TEXT,educational_qualification TEXT,current_occupation TEXT,career_preference TEXT,preferred_callback_time TEXT,callback_datetime TEXT,interest_status TEXT,consent_to_collect_details INTEGER CHECK(consent_to_collect_details=1),consent_to_callback INTEGER,do_not_call INTEGER DEFAULT 0,wrong_number INTEGER DEFAULT 0,unanswered_questions TEXT DEFAULT '[]',objection_summary TEXT,call_summary TEXT,call_disposition TEXT,qualified_lead INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS outcomes(reason TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS suppression(digest TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS secret(key BLOB);
            INSERT INTO secret SELECT randomblob(32) WHERE NOT EXISTS (SELECT 1 FROM secret);
            """)
            for table in ("leads", "outcomes"):
                db.execute(
                    f"DELETE FROM {table} WHERE created_at < datetime('now',?)",
                    (f"-{int(CFG['retention_days'])} days",),
                )
        self.path.chmod(0o600)

    def connect(self):
        return sqlite3.connect(self.path)

    def digest(self, db, number):
        return hmac.new(
            db.execute("SELECT key FROM secret").fetchone()[0],
            number.encode(),
            hashlib.sha256,
        ).hexdigest()

    def outcome(self, reason, number):
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO outcomes(reason) VALUES (?)", (reason,))
            if reason == "do_not_call" and number:
                db.execute(
                    "INSERT OR IGNORE INTO suppression VALUES (?)",
                    (self.digest(db, number),),
                )
                db.execute("DELETE FROM leads WHERE mobile_number=?", (number,))

    def save(self, session, callback):
        if not session.consent or session.state != "callback":
            raise ValueError("Confirmation required")
        data = dict(session.fields)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            number = data.get("mobile_number")
            if (
                number
                and db.execute(
                    "SELECT 1 FROM suppression WHERE digest=?",
                    (self.digest(db, number),),
                ).fetchone()
            ):
                return False
            data.update(
                candidate_id=str(uuid.uuid4()),
                mobile_confirmed=session.mobile_confirmed,
                interest_status=session.interest_status,
                consent_to_collect_details=1,
                consent_to_callback=callback,
                qualified_lead=bool(
                    callback and session.interested and session.mobile_confirmed
                ),
                unanswered_questions=json.dumps(session.unanswered),
                objection_summary=", ".join(sorted(session.objections)),
                call_summary=session.reason,
                callback_datetime=callback_time(
                    data.get("preferred_callback_time", "")
                ),
                call_disposition=session.reason,
            )
            db.execute(
                f"INSERT INTO leads ({','.join(data)}) VALUES ({','.join('?' for _ in data)})",
                tuple(data.values()),
            )

        return True

    def delete(self, candidate_id):
        with closing(self.connect()) as db, db:
            db.execute("DELETE FROM leads WHERE candidate_id=?", (candidate_id,))

    def export(self, path):
        with (
            closing(self.connect()) as db,
            open(path, "w", encoding="utf-8-sig", newline="") as file,
        ):
            rows = db.execute("SELECT * FROM leads")
            writer = csv.writer(file)
            writer.writerow([c[0] for c in rows.description])
            for row in rows:
                writer.writerow(
                    [
                        "'" + x
                        if isinstance(x, str)
                        and x.lstrip().startswith(("=", "+", "-", "@"))
                        else x
                        for x in row
                    ]
                )
