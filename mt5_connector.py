from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional
import pandas as pd

try:
    import MetaTrader5 as mt5
except Exception:  # Allows app to open even before MetaTrader5 is installed.
    mt5 = None


class MT5ConnectionError(RuntimeError):
    pass


def is_mt5_available() -> bool:
    return mt5 is not None


def connect(path: Optional[str] = None, login: Optional[int] = None, password: Optional[str] = None, server: Optional[str] = None) -> bool:
    """Connect to the local MT5 terminal.

    If login credentials are omitted, this uses the account already logged in inside MT5.
    """
    if mt5 is None:
        raise MT5ConnectionError("MetaTrader5 package is not installed. Run: pip install MetaTrader5")

    kwargs: dict[str, Any] = {}
    if path:
        kwargs["path"] = path

    initialized = mt5.initialize(**kwargs)
    if not initialized:
        raise MT5ConnectionError(f"MT5 initialize failed: {mt5.last_error()}")

    if login and password and server:
        logged_in = mt5.login(int(login), password=password, server=server)
        if not logged_in:
            raise MT5ConnectionError(f"MT5 login failed: {mt5.last_error()}")

    return True


def shutdown() -> None:
    if mt5 is not None:
        try:
            mt5.shutdown()
        except Exception:
            pass


def _namedtuples_to_df(items: Any) -> pd.DataFrame:
    if items is None or len(items) == 0:
        return pd.DataFrame()
    rows = [item._asdict() for item in items]
    return pd.DataFrame(rows)


def get_account_info() -> dict[str, Any]:
    info = mt5.account_info()
    if info is None:
        raise MT5ConnectionError(f"account_info failed: {mt5.last_error()}")
    return dict(info._asdict())


def get_open_positions() -> pd.DataFrame:
    positions = mt5.positions_get()
    df = _namedtuples_to_df(positions)
    if df.empty:
        return df
    for col in ["time", "time_update"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], unit="s", errors="coerce")
    return df


def get_history_deals(days: int = 365) -> pd.DataFrame:
    utc_to = datetime.now()
    utc_from = utc_to - timedelta(days=days)
    deals = mt5.history_deals_get(utc_from, utc_to)
    df = _namedtuples_to_df(deals)
    if df.empty:
        return df
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], unit="s", errors="coerce")
    return df


def get_rates(symbol: str, timeframe_name: str = "H1", bars: int = 500) -> pd.DataFrame:
    timeframe_map = {
        "M1": mt5.TIMEFRAME_M1,
        "M5": mt5.TIMEFRAME_M5,
        "M15": mt5.TIMEFRAME_M15,
        "M30": mt5.TIMEFRAME_M30,
        "H1": mt5.TIMEFRAME_H1,
        "H4": mt5.TIMEFRAME_H4,
        "D1": mt5.TIMEFRAME_D1,
    }
    timeframe = timeframe_map.get(timeframe_name.upper(), mt5.TIMEFRAME_H1)
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, bars)
    df = _namedtuples_to_df(rates)
    if df.empty:
        return df
    df["time"] = pd.to_datetime(df["time"], unit="s", errors="coerce")
    return df
