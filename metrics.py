from __future__ import annotations

import numpy as np
import pandas as pd


def prepare_deals(deals: pd.DataFrame) -> pd.DataFrame:
    if deals is None or deals.empty:
        return pd.DataFrame()
    df = deals.copy()
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], errors="coerce")
    numeric_cols = ["ticket", "position_id", "order_id", "type", "entry", "profit", "commission", "swap", "fee", "volume", "price"]
    for col in numeric_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    for col in ["profit", "commission", "swap", "fee", "volume"]:
        if col not in df.columns:
            df[col] = 0
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    df["net_profit"] = df["profit"] + df["commission"] + df["swap"] + df["fee"]
    if "symbol" not in df.columns:
        df["symbol"] = ""
    df["symbol"] = df["symbol"].fillna("").astype(str)
    if "position_id" in df.columns:
        df["trade_key"] = df["position_id"].where(df["position_id"].fillna(0) != 0, df.get("ticket", pd.Series(index=df.index))).astype("Int64").astype(str)
    else:
        df["trade_key"] = df["ticket"].astype("Int64").astype(str) if "ticket" in df.columns else df.index.astype(str)
    return df


def closed_trade_rows(deals: pd.DataFrame) -> pd.DataFrame:
    """Return one row per REAL closed trade/position, not one row per MT5 deal.

    MT5 history_deals_get returns several rows for one trade: entry deal, exit deal,
    commissions, swaps, balance rows, etc. The dashboard must count closed positions,
    so we aggregate by position_id/trade_key and ignore deposit/withdrawal rows with no symbol.
    """
    df = prepare_deals(deals)
    if df.empty:
        return df

    # Keep actual market deals only. Balance/deposit rows usually have empty symbol and position_id = 0.
    market = df[df["symbol"].str.strip() != ""].copy()
    if market.empty:
        return pd.DataFrame()

    # Closing deals in MT5 normally have entry != 0 and carry realized P/L. But some brokers
    # report fees/adjustments separately, so use all rows in the same position_id when the
    # position has at least one closing/P&L row.
    if "position_id" in market.columns:
        market["position_id"] = pd.to_numeric(market["position_id"], errors="coerce").fillna(0)
        market = market[market["position_id"] != 0].copy()
        if market.empty:
            return pd.DataFrame()

    entry_series = pd.to_numeric(market.get("entry", pd.Series(0, index=market.index)), errors="coerce").fillna(0)
    has_realized = (market["net_profit"].abs() > 1e-9) | (entry_series != 0)
    valid_keys = set(market.loc[has_realized, "trade_key"].astype(str))
    market = market[market["trade_key"].astype(str).isin(valid_keys)].copy()
    if market.empty:
        return pd.DataFrame()

    rows = []
    for key, grp in market.groupby("trade_key", dropna=False):
        grp = grp.sort_values("time")
        close_candidates = grp[(pd.to_numeric(grp.get("entry", 0), errors="coerce").fillna(0) != 0) | (grp["net_profit"].abs() > 1e-9)]
        close_row = close_candidates.tail(1).iloc[0] if not close_candidates.empty else grp.tail(1).iloc[0]
        open_row = grp.head(1).iloc[0]
        row = close_row.to_dict()
        row["trade_key"] = str(key)
        row["time"] = close_row.get("time")
        row["symbol"] = close_row.get("symbol") or open_row.get("symbol")
        row["volume"] = float(pd.to_numeric(grp.get("volume", pd.Series(dtype=float)), errors="coerce").fillna(0).max())
        row["open_price"] = open_row.get("price")
        row["close_price"] = close_row.get("price")
        row["net_profit"] = float(grp["net_profit"].sum())
        row["profit"] = float(pd.to_numeric(grp.get("profit", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
        row["commission"] = float(pd.to_numeric(grp.get("commission", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
        row["swap"] = float(pd.to_numeric(grp.get("swap", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
        row["fee"] = float(pd.to_numeric(grp.get("fee", pd.Series(dtype=float)), errors="coerce").fillna(0).sum())
        row["deal_count"] = int(len(grp))
        rows.append(row)

    closed = pd.DataFrame(rows)
    if closed.empty:
        return closed
    closed["time"] = pd.to_datetime(closed["time"], errors="coerce")
    closed = closed.sort_values("time")
    closed["cumulative_profit"] = closed["net_profit"].cumsum()
    closed["date"] = closed["time"].dt.date.astype(str)
    return closed


def performance_summary(deals: pd.DataFrame) -> dict[str, float]:
    closed = closed_trade_rows(deals)
    if closed.empty:
        return {"total_trades": 0, "net_profit": 0.0, "win_rate": 0.0, "profit_factor": 0.0, "avg_win": 0.0, "avg_loss": 0.0, "max_drawdown": 0.0}
    wins = closed[closed["net_profit"] > 0]
    losses = closed[closed["net_profit"] < 0]
    gross_profit = wins["net_profit"].sum()
    gross_loss = abs(losses["net_profit"].sum())
    equity = closed["cumulative_profit"]
    running_max = equity.cummax()
    drawdown = equity - running_max
    return {
        "total_trades": int(len(closed)),
        "net_profit": float(closed["net_profit"].sum()),
        "win_rate": float(len(wins) / len(closed) * 100) if len(closed) else 0.0,
        "profit_factor": float(gross_profit / gross_loss) if gross_loss else float("inf") if gross_profit > 0 else 0.0,
        "avg_win": float(wins["net_profit"].mean()) if len(wins) else 0.0,
        "avg_loss": float(losses["net_profit"].mean()) if len(losses) else 0.0,
        "max_drawdown": float(drawdown.min()) if len(drawdown) else 0.0,
    }


def daily_pnl(deals: pd.DataFrame) -> pd.DataFrame:
    closed = closed_trade_rows(deals)
    if closed.empty:
        return pd.DataFrame(columns=["date", "net_profit"])
    return closed.groupby("date", as_index=False)["net_profit"].sum()


def symbol_pnl(deals: pd.DataFrame) -> pd.DataFrame:
    closed = closed_trade_rows(deals)
    if closed.empty or "symbol" not in closed.columns:
        return pd.DataFrame(columns=["symbol", "net_profit"])
    out = closed.groupby("symbol", as_index=False)["net_profit"].sum()
    return out.sort_values("net_profit", ascending=True)


def merge_journal_with_trades(deals: pd.DataFrame, journal: pd.DataFrame) -> pd.DataFrame:
    closed = closed_trade_rows(deals)
    if closed.empty or journal is None or journal.empty:
        return pd.DataFrame()
    j = journal.copy()
    j["trade_key"] = j["trade_key"].astype(str)
    closed["trade_key"] = closed["trade_key"].astype(str)
    merged = closed.merge(j, on="trade_key", how="inner", suffixes=("_trade", "_journal"))
    for col in ["discipline_score", "confidence", "fear", "greed", "stress", "patience"]:
        if col in merged.columns:
            merged[col] = pd.to_numeric(merged[col], errors="coerce")
    return merged


def discipline_summary(journal: pd.DataFrame) -> dict[str, float]:
    if journal is None or journal.empty:
        return {"avg_discipline": 0, "avg_stress": 0, "avg_fear": 0, "avg_greed": 0, "journaled_trades": 0}
    j = journal.copy()
    for col in ["discipline_score", "stress", "fear", "greed"]:
        if col in j.columns:
            j[col] = pd.to_numeric(j[col], errors="coerce")
    return {
        "avg_discipline": float(j["discipline_score"].mean()) if "discipline_score" in j else 0,
        "avg_stress": float(j["stress"].mean()) if "stress" in j else 0,
        "avg_fear": float(j["fear"].mean()) if "fear" in j else 0,
        "avg_greed": float(j["greed"].mean()) if "greed" in j else 0,
        "journaled_trades": int(len(j)),
    }
