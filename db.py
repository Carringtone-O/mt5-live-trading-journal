from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

import pandas as pd

DB_PATH = Path(__file__).resolve().parent / "journal.db"
EXPORT_DIR = Path(__file__).resolve().parent / "exports"
SCREENSHOT_DIR = Path(__file__).resolve().parent / "data" / "screenshots"

EXPORT_DIR.mkdir(exist_ok=True)
SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS account_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            captured_at TEXT NOT NULL,
            login INTEGER,
            name TEXT,
            server TEXT,
            currency TEXT,
            leverage INTEGER,
            balance REAL,
            equity REAL,
            margin REAL,
            margin_free REAL,
            profit REAL,
            raw_json TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS deals (
            ticket INTEGER PRIMARY KEY,
            order_id INTEGER,
            position_id INTEGER,
            time TEXT,
            symbol TEXT,
            type INTEGER,
            entry INTEGER,
            volume REAL,
            price REAL,
            profit REAL,
            commission REAL,
            swap REAL,
            fee REAL,
            magic INTEGER,
            comment TEXT,
            raw_json TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS positions (
            ticket INTEGER PRIMARY KEY,
            captured_at TEXT NOT NULL,
            time TEXT,
            symbol TEXT,
            type INTEGER,
            volume REAL,
            price_open REAL,
            price_current REAL,
            sl REAL,
            tp REAL,
            profit REAL,
            magic INTEGER,
            comment TEXT,
            raw_json TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS journal_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            trade_key TEXT UNIQUE NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            strategy TEXT,
            setup TEXT,
            session TEXT,
            timeframe TEXT,
            emotion_before TEXT,
            emotion_after TEXT,
            confidence INTEGER,
            fear INTEGER,
            greed INTEGER,
            stress INTEGER,
            patience INTEGER,
            discipline_score INTEGER,
            followed_plan INTEGER,
            waited_for_setup INTEGER,
            risk_reward_ok INTEGER,
            used_stop_loss INTEGER,
            did_not_move_sl INTEGER,
            respected_risk INTEGER,
            no_revenge_trade INTEGER,
            no_overtrade INTEGER,
            accepted_loss INTEGER,
            entry_reason TEXT,
            exit_reason TEXT,
            mistake TEXT,
            lesson TEXT,
            notes TEXT,
            screenshot_path TEXT
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS daily_reflections (
            date TEXT PRIMARY KEY,
            mood TEXT,
            focus_score INTEGER,
            sleep_quality INTEGER,
            stress INTEGER,
            discipline_score INTEGER,
            traded_when_tired INTEGER,
            followed_daily_loss_limit INTEGER,
            notes TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )



    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS discord_notifications (
            ticket INTEGER PRIMARY KEY,
            notified_at TEXT NOT NULL
        )
        """
    )

    conn.commit()
    conn.close()


def _clean_value(value: Any) -> Any:
    if pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def save_account_snapshot(account: dict[str, Any]) -> None:
    conn = get_conn()
    cur = conn.cursor()
    captured_at = pd.Timestamp.now().isoformat()
    cur.execute(
        """
        INSERT INTO account_snapshots (
            captured_at, login, name, server, currency, leverage, balance, equity,
            margin, margin_free, profit, raw_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            captured_at,
            account.get("login"),
            account.get("name"),
            account.get("server"),
            account.get("currency"),
            account.get("leverage"),
            account.get("balance"),
            account.get("equity"),
            account.get("margin"),
            account.get("margin_free"),
            account.get("profit"),
            json.dumps(account, default=str),
        ),
    )
    conn.commit()
    conn.close()


def save_deals(df: pd.DataFrame) -> int:
    if df is None or df.empty:
        return 0
    conn = get_conn()
    cur = conn.cursor()
    count = 0
    for _, row in df.iterrows():
        raw = {k: _clean_value(v) for k, v in row.to_dict().items()}
        ticket = raw.get("ticket")
        if ticket is None:
            continue
        cur.execute(
            """
            INSERT OR REPLACE INTO deals (
                ticket, order_id, position_id, time, symbol, type, entry, volume,
                price, profit, commission, swap, fee, magic, comment, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(ticket),
                raw.get("order"),
                raw.get("position_id"),
                raw.get("time"),
                raw.get("symbol"),
                raw.get("type"),
                raw.get("entry"),
                raw.get("volume"),
                raw.get("price"),
                raw.get("profit"),
                raw.get("commission"),
                raw.get("swap"),
                raw.get("fee"),
                raw.get("magic"),
                raw.get("comment"),
                json.dumps(raw, default=str),
            ),
        )
        count += 1
    conn.commit()
    conn.close()
    return count


def save_positions(df: pd.DataFrame) -> int:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM positions")
    if df is None or df.empty:
        conn.commit()
        conn.close()
        return 0
    captured_at = pd.Timestamp.now().isoformat()
    count = 0
    for _, row in df.iterrows():
        raw = {k: _clean_value(v) for k, v in row.to_dict().items()}
        ticket = raw.get("ticket")
        if ticket is None:
            continue
        cur.execute(
            """
            INSERT OR REPLACE INTO positions (
                ticket, captured_at, time, symbol, type, volume, price_open,
                price_current, sl, tp, profit, magic, comment, raw_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(ticket),
                captured_at,
                raw.get("time"),
                raw.get("symbol"),
                raw.get("type"),
                raw.get("volume"),
                raw.get("price_open"),
                raw.get("price_current"),
                raw.get("sl"),
                raw.get("tp"),
                raw.get("profit"),
                raw.get("magic"),
                raw.get("comment"),
                json.dumps(raw, default=str),
            ),
        )
        count += 1
    conn.commit()
    conn.close()
    return count


def read_sql(query: str, params: tuple[Any, ...] = ()) -> pd.DataFrame:
    conn = get_conn()
    try:
        return pd.read_sql_query(query, conn, params=params)
    finally:
        conn.close()


def get_deals() -> pd.DataFrame:
    return read_sql("SELECT * FROM deals ORDER BY time")


def get_positions() -> pd.DataFrame:
    return read_sql("SELECT * FROM positions ORDER BY captured_at DESC, symbol")


def get_account_snapshots() -> pd.DataFrame:
    return read_sql("SELECT * FROM account_snapshots ORDER BY captured_at")


def get_journal_entries() -> pd.DataFrame:
    return read_sql("SELECT * FROM journal_entries ORDER BY updated_at DESC")


def get_daily_reflections() -> pd.DataFrame:
    return read_sql("SELECT * FROM daily_reflections ORDER BY date DESC")


def upsert_journal_entry(data: dict[str, Any]) -> None:
    now = pd.Timestamp.now().isoformat()
    data = data.copy()
    data.setdefault("created_at", now)
    data["updated_at"] = now

    fields = [
        "trade_key", "created_at", "updated_at", "strategy", "setup", "session", "timeframe",
        "emotion_before", "emotion_after", "confidence", "fear", "greed", "stress", "patience",
        "discipline_score", "followed_plan", "waited_for_setup", "risk_reward_ok", "used_stop_loss",
        "did_not_move_sl", "respected_risk", "no_revenge_trade", "no_overtrade", "accepted_loss",
        "entry_reason", "exit_reason", "mistake", "lesson", "notes", "screenshot_path"
    ]
    placeholders = ", ".join(["?"] * len(fields))
    update_clause = ", ".join([f"{f}=excluded.{f}" for f in fields if f not in ["trade_key", "created_at"]])
    values = [data.get(f) for f in fields]

    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        f"""
        INSERT INTO journal_entries ({', '.join(fields)}) VALUES ({placeholders})
        ON CONFLICT(trade_key) DO UPDATE SET {update_clause}
        """,
        values,
    )
    conn.commit()
    conn.close()


def upsert_daily_reflection(data: dict[str, Any]) -> None:
    now = pd.Timestamp.now().isoformat()
    data = data.copy()
    data["updated_at"] = now
    fields = [
        "date", "mood", "focus_score", "sleep_quality", "stress", "discipline_score",
        "traded_when_tired", "followed_daily_loss_limit", "notes", "updated_at"
    ]
    placeholders = ", ".join(["?"] * len(fields))
    update_clause = ", ".join([f"{f}=excluded.{f}" for f in fields if f != "date"])
    values = [data.get(f) for f in fields]
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        f"""
        INSERT INTO daily_reflections ({', '.join(fields)}) VALUES ({placeholders})
        ON CONFLICT(date) DO UPDATE SET {update_clause}
        """,
        values,
    )
    conn.commit()
    conn.close()


def export_to_excel() -> Path:
    path = EXPORT_DIR / f"mt5_journal_export_{pd.Timestamp.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        get_deals().to_excel(writer, sheet_name="Deals", index=False)
        get_positions().to_excel(writer, sheet_name="Open Positions", index=False)
        get_account_snapshots().to_excel(writer, sheet_name="Account Snapshots", index=False)
        get_journal_entries().to_excel(writer, sheet_name="Journal Entries", index=False)
        get_daily_reflections().to_excel(writer, sheet_name="Daily Reflections", index=False)
    return path



def get_deal_tickets() -> set[int]:
    conn = get_conn()
    cur = conn.cursor()
    try:
        rows = cur.execute("SELECT ticket FROM deals").fetchall()
        return {int(row[0]) for row in rows if row[0] is not None}
    finally:
        conn.close()


def get_app_settings() -> dict[str, str]:
    conn = get_conn()
    cur = conn.cursor()
    try:
        rows = cur.execute("SELECT key, value FROM app_settings").fetchall()
        return {str(row[0]): row[1] for row in rows}
    finally:
        conn.close()


def set_app_setting(key: str, value: Any) -> None:
    now = pd.Timestamp.now().isoformat()
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """,
        (key, "" if value is None else str(value), now),
    )
    conn.commit()
    conn.close()


def set_app_settings(values: dict[str, Any]) -> None:
    for key, value in values.items():
        set_app_setting(key, value)


def get_notified_deal_tickets() -> set[int]:
    conn = get_conn()
    cur = conn.cursor()
    try:
        rows = cur.execute("SELECT ticket FROM discord_notifications").fetchall()
        return {int(row[0]) for row in rows if row[0] is not None}
    finally:
        conn.close()


def mark_deals_notified(tickets: list[int]) -> None:
    if not tickets:
        return
    now = pd.Timestamp.now().isoformat()
    conn = get_conn()
    cur = conn.cursor()
    cur.executemany(
        "INSERT OR IGNORE INTO discord_notifications (ticket, notified_at) VALUES (?, ?)",
        [(int(ticket), now) for ticket in tickets if ticket is not None],
    )
    conn.commit()
    conn.close()



def data_status() -> dict[str, int]:
    """Return simple counts that help the UI show whether demo data is still present."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        total_deals = cur.execute("SELECT COUNT(*) FROM deals").fetchone()[0]
        sample_deals = cur.execute("SELECT COUNT(*) FROM deals WHERE LOWER(COALESCE(comment, '')) LIKE 'sample%'").fetchone()[0]
        total_positions = cur.execute("SELECT COUNT(*) FROM positions").fetchone()[0]
        sample_positions = cur.execute("SELECT COUNT(*) FROM positions WHERE LOWER(COALESCE(comment, '')) LIKE 'sample%'").fetchone()[0]
        total_account = cur.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0]
        sample_account = cur.execute("SELECT COUNT(*) FROM account_snapshots WHERE LOWER(COALESCE(name, '')) LIKE 'sample%' OR LOWER(COALESCE(server, '')) LIKE 'demo-server%'").fetchone()[0]
        total_journal = cur.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
        sample_journal = cur.execute("SELECT COUNT(*) FROM journal_entries WHERE LOWER(COALESCE(notes, '')) LIKE '%sample%' OR LOWER(COALESCE(entry_reason, '')) LIKE '%sample%'").fetchone()[0]
        return {
            "total_deals": int(total_deals or 0),
            "sample_deals": int(sample_deals or 0),
            "real_deals": int((total_deals or 0) - (sample_deals or 0)),
            "total_positions": int(total_positions or 0),
            "sample_positions": int(sample_positions or 0),
            "total_account": int(total_account or 0),
            "sample_account": int(sample_account or 0),
            "total_journal": int(total_journal or 0),
            "sample_journal": int(sample_journal or 0),
        }
    finally:
        conn.close()


def delete_sample_data() -> int:
    """Remove only demo/sample rows, preserving real MT5 rows and saved Discord/MT5 settings."""
    conn = get_conn()
    cur = conn.cursor()
    deleted = 0
    try:
        sample_keys = [
            str(row[0]) for row in cur.execute(
                "SELECT COALESCE(position_id, ticket) FROM deals WHERE LOWER(COALESCE(comment, '')) LIKE 'sample%'"
            ).fetchall()
            if row[0] is not None
        ]
        for sql in [
            "DELETE FROM deals WHERE LOWER(COALESCE(comment, '')) LIKE 'sample%'",
            "DELETE FROM positions WHERE LOWER(COALESCE(comment, '')) LIKE 'sample%'",
            "DELETE FROM account_snapshots WHERE LOWER(COALESCE(name, '')) LIKE 'sample%' OR LOWER(COALESCE(server, '')) LIKE 'demo-server%'",
            "DELETE FROM daily_reflections WHERE LOWER(COALESCE(notes, '')) LIKE '%sample%'",
        ]:
            cur.execute(sql)
            deleted += cur.rowcount if cur.rowcount != -1 else 0
        if sample_keys:
            cur.executemany("DELETE FROM journal_entries WHERE trade_key = ?", [(k,) for k in sample_keys])
            deleted += cur.rowcount if cur.rowcount != -1 else 0
        cur.execute("DELETE FROM journal_entries WHERE LOWER(COALESCE(notes, '')) LIKE '%sample%' OR LOWER(COALESCE(entry_reason, '')) LIKE '%sample%'")
        deleted += cur.rowcount if cur.rowcount != -1 else 0
        conn.commit()
        return int(deleted)
    finally:
        conn.close()


def clear_trade_data_keep_settings() -> None:
    """Danger-zone reset: remove journal/trade/account data but keep MT5/Discord settings."""
    conn = get_conn()
    cur = conn.cursor()
    try:
        for table in ["account_snapshots", "deals", "positions", "journal_entries", "daily_reflections", "discord_notifications"]:
            cur.execute(f"DELETE FROM {table}")
        conn.commit()
    finally:
        conn.close()
