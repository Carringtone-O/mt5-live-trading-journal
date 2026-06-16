from __future__ import annotations

from typing import Any
import requests
import pandas as pd

DISCORD_MAX_MESSAGE_LENGTH = 1900


class DiscordNotificationError(RuntimeError):
    pass


def send_message(webhook_url: str, content: str, username: str = "MT5 Journal") -> None:
    """Send a plain text message to a Discord channel through an incoming webhook."""
    webhook_url = (webhook_url or "").strip()
    if not webhook_url:
        raise DiscordNotificationError("Discord webhook URL is empty.")

    if len(content) > DISCORD_MAX_MESSAGE_LENGTH:
        content = content[: DISCORD_MAX_MESSAGE_LENGTH - 3] + "..."

    response = requests.post(
        webhook_url,
        json={"content": content, "username": username},
        timeout=12,
    )
    if response.status_code not in (200, 204):
        raise DiscordNotificationError(f"Discord notification failed: HTTP {response.status_code} - {response.text[:250]}")


def _money(value: Any) -> str:
    try:
        value = float(value)
    except Exception:
        value = 0.0
    sign = "+" if value > 0 else ""
    return f"{sign}{value:,.2f}"


def format_trade_alert(trades: pd.DataFrame, max_rows: int = 8) -> str:
    """Create a compact Discord message for newly imported MT5 trades."""
    if trades is None or trades.empty:
        return ""

    df = trades.copy()
    if "time" in df.columns:
        df["time"] = pd.to_datetime(df["time"], errors="coerce")
    for col in ["profit", "commission", "swap", "fee", "volume"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    for col in ["profit", "commission", "swap", "fee"]:
        if col not in df.columns:
            df[col] = 0
    df["net_profit"] = df["profit"] + df["commission"] + df["swap"] + df["fee"]
    df = df.sort_values("time", ascending=False)

    total = float(df["net_profit"].sum())
    wins = int((df["net_profit"] > 0).sum())
    losses = int((df["net_profit"] < 0).sum())

    lines = [
        "📈 **MT5 Journal Alert**",
        f"New imported closed trade/deal count: **{len(df)}**",
        f"Net result: **{_money(total)}** | Wins: **{wins}** | Losses: **{losses}**",
        "",
    ]

    for _, row in df.head(max_rows).iterrows():
        time_value = row.get("time", "")
        if hasattr(time_value, "strftime") and not pd.isna(time_value):
            time_text = time_value.strftime("%Y-%m-%d %H:%M")
        else:
            time_text = str(time_value or "")
        symbol = str(row.get("symbol") or "Unknown")
        volume = row.get("volume", "")
        ticket = row.get("ticket", "")
        lines.append(f"• `{time_text}` **{symbol}** vol `{volume}` P/L **{_money(row.get('net_profit', 0))}** ticket `{ticket}`")

    if len(df) > max_rows:
        lines.append(f"…and {len(df) - max_rows} more.")

    lines.append("")
    lines.append("Open the journal dashboard to add emotion, discipline, mistake, and lesson notes.")
    return "\n".join(lines)


def format_daily_reflection_alert(data: dict[str, Any]) -> str:
    return "\n".join(
        [
            "🧠 **Daily Trading Reflection Saved**",
            f"Date: **{data.get('date', '')}**",
            f"Mood: **{data.get('mood') or 'Not set'}**",
            f"Focus: **{data.get('focus_score', '')}/10** | Discipline: **{data.get('discipline_score', '')}/10** | Stress: **{data.get('stress', '')}/10**",
            f"Traded while tired: **{'Yes' if int(data.get('traded_when_tired') or 0) else 'No'}**",
            f"Followed daily loss limit: **{'Yes' if int(data.get('followed_daily_loss_limit') or 0) else 'No'}**",
            f"Notes: {data.get('notes') or 'None'}",
        ]
    )
