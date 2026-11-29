import sqlite3
from pathlib import Path
from datetime import datetime, timezone, date

class Database:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id INTEGER PRIMARY KEY,
                    credits INTEGER NOT NULL DEFAULT 0,
                    phone TEXT,
                    pending_phone TEXT,
                    phone_verified INTEGER NOT NULL DEFAULT 0,
                    last_daily TEXT
                );
                CREATE TABLE IF NOT EXISTS ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    amount INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sms_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)

    def connect(self):
        con = sqlite3.connect(self.path, timeout=20)
        con.execute("PRAGMA journal_mode=WAL")
        return con

    def ensure_user(self, user_id: int, starting_credits: int = 0):
        with self.connect() as con:
            cur = con.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,))
            if cur.fetchone():
                return False
            con.execute("INSERT INTO users(user_id, credits) VALUES(?, ?)", (user_id, starting_credits))
            if starting_credits:
                con.execute(
                    "INSERT INTO ledger(user_id, amount, reason, created_at) VALUES(?,?,?,?)",
                    (user_id, starting_credits, "Starting credits", datetime.now(timezone.utc).isoformat())
                )
            return True

    def balance(self, user_id: int) -> int:
        with self.connect() as con:
            row = con.execute("SELECT credits FROM users WHERE user_id=?", (user_id,)).fetchone()
            return row[0] if row else 0

    def add_credits(self, user_id: int, amount: int, reason: str) -> int:
        with self.connect() as con:
            con.execute("UPDATE users SET credits=MAX(0, credits+?) WHERE user_id=?", (amount, user_id))
            new_balance = con.execute("SELECT credits FROM users WHERE user_id=?", (user_id,)).fetchone()[0]
            actual_delta = con.execute("SELECT credits FROM users WHERE user_id=?", (user_id,)).fetchone()[0]
            con.execute(
                "INSERT INTO ledger(user_id, amount, reason, created_at) VALUES(?,?,?,?)",
                (user_id, amount, reason, datetime.now(timezone.utc).isoformat())
            )
            return new_balance

    def claim_daily(self, user_id: int, amount: int):
        today = date.today().isoformat()
        with self.connect() as con:
            row = con.execute("SELECT last_daily, credits FROM users WHERE user_id=?", (user_id,)).fetchone()
            if not row:
                con.execute("INSERT INTO users(user_id, credits) VALUES(?,0)", (user_id,))
                last_daily, credits = None, 0
            else:
                last_daily, credits = row
            if last_daily == today:
                return False, credits
            con.execute("UPDATE users SET credits=credits+?, last_daily=? WHERE user_id=?", (amount, today, user_id))
            con.execute(
                "INSERT INTO ledger(user_id, amount, reason, created_at) VALUES(?,?,?,?)",
                (user_id, amount, "Daily reward", datetime.now(timezone.utc).isoformat())
            )
            return True, credits + amount

    def set_pending_phone(self, user_id: int, phone: str):
        with self.connect() as con:
            con.execute(
                "INSERT INTO users(user_id, pending_phone) VALUES(?,?) "
                "ON CONFLICT(user_id) DO UPDATE SET pending_phone=excluded.pending_phone",
                (user_id, phone)
            )

    def pending_phone(self, user_id: int):
        with self.connect() as con:
            row = con.execute("SELECT pending_phone FROM users WHERE user_id=?", (user_id,)).fetchone()
            return row[0] if row else None

    def confirm_phone(self, user_id: int, phone: str):
        with self.connect() as con:
            con.execute(
                "UPDATE users SET phone=?, pending_phone=NULL, phone_verified=1 WHERE user_id=?",
                (phone, user_id)
            )

    def verified_phone(self, user_id: int):
        with self.connect() as con:
            row = con.execute(
                "SELECT phone FROM users WHERE user_id=? AND phone_verified=1", (user_id,)
            ).fetchone()
            return row[0] if row else None

    def revoke_phone(self, user_id: int):
        with self.connect() as con:
            con.execute(
                "UPDATE users SET phone=NULL, pending_phone=NULL, phone_verified=0 WHERE user_id=?",
                (user_id,)
            )

    def sms_count_today(self, user_id: int) -> int:
        today = date.today().isoformat()
        with self.connect() as con:
            return con.execute(
                "SELECT COUNT(*) FROM sms_log WHERE user_id=? AND substr(created_at,1,10)=?",
                (user_id, today)
            ).fetchone()[0]

    def record_sms(self, user_id: int):
        with self.connect() as con:
            con.execute(
                "INSERT INTO sms_log(user_id, created_at) VALUES(?,?)",
                (user_id, datetime.now(timezone.utc).isoformat())
            )

    def history(self, user_id: int, limit: int = 10):
        with self.connect() as con:
            return con.execute(
                "SELECT substr(created_at,1,16), amount, reason FROM ledger "
                "WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit)
            ).fetchall()
