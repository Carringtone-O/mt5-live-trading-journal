from __future__ import annotations

import random
from datetime import datetime, timedelta
import pandas as pd

from db import save_account_snapshot, save_deals, save_positions, upsert_journal_entry, upsert_daily_reflection


SYMBOLS = ["XAUUSD", "EURUSD", "GBPUSD", "US30", "NAS100"]
EMOTIONS = ["Calm", "Confident", "Anxious", "Impatient", "Greedy", "Fearful", "Focused"]
MISTAKES = ["None", "Entered early", "Moved stop loss", "Overtraded", "Exited too early", "Ignored news"]


def create_sample_data(days: int = 45, trades: int = 80) -> None:
    now = datetime.now()

    # Account equity snapshots
    equity = 1000.0
    for i in range(days):
        change = random.uniform(-25, 45)
        equity += change
        save_account_snapshot(
            {
                "login": 10000001,
                "name": "Sample Account",
                "server": "Demo-Server",
                "currency": "USD",
                "leverage": 500,
                "balance": round(equity, 2),
                "equity": round(equity + random.uniform(-10, 10), 2),
                "margin": round(random.uniform(0, 150), 2),
                "margin_free": round(equity - random.uniform(0, 150), 2),
                "profit": round(change, 2),
            }
        )

    rows = []
    base_ticket = random.randint(7000000, 9000000)
    for i in range(trades):
        t = now - timedelta(days=random.randint(0, days), hours=random.randint(0, 23), minutes=random.randint(0, 59))
        symbol = random.choice(SYMBOLS)
        profit = round(random.choice([1, -1]) * random.uniform(3, 70), 2)
        # Slight positive edge for demo data
        if random.random() < 0.55:
            profit = abs(profit)
        ticket = base_ticket + i
        position_id = 500000 + i
        rows.append(
            {
                "ticket": ticket,
                "order": ticket - 1000,
                "position_id": position_id,
                "time": pd.Timestamp(t),
                "symbol": symbol,
                "type": random.choice([0, 1]),
                "entry": 1,
                "volume": random.choice([0.01, 0.02, 0.03, 0.05, 0.10]),
                "price": round(random.uniform(1.0, 2500.0), 5),
                "profit": profit,
                "commission": round(random.uniform(-2.0, 0), 2),
                "swap": round(random.uniform(-1.2, 0.5), 2),
                "fee": 0,
                "magic": 0,
                "comment": "sample",
            }
        )

        if i % 2 == 0:
            score = random.randint(4, 10)
            upsert_journal_entry(
                {
                    "trade_key": str(position_id),
                    "strategy": random.choice(["Breakout", "Trend pullback", "Support/resistance", "Liquidity sweep"]),
                    "setup": random.choice(["A+", "B", "C"]),
                    "session": random.choice(["London", "New York", "Asian"]),
                    "timeframe": random.choice(["M15", "M30", "H1", "H4"]),
                    "emotion_before": random.choice(EMOTIONS),
                    "emotion_after": random.choice(EMOTIONS),
                    "confidence": random.randint(3, 10),
                    "fear": random.randint(1, 10),
                    "greed": random.randint(1, 10),
                    "stress": random.randint(1, 10),
                    "patience": random.randint(3, 10),
                    "discipline_score": score,
                    "followed_plan": int(score >= 6),
                    "waited_for_setup": int(score >= 6),
                    "risk_reward_ok": int(score >= 5),
                    "used_stop_loss": 1,
                    "did_not_move_sl": int(score >= 7),
                    "respected_risk": int(score >= 6),
                    "no_revenge_trade": int(score >= 7),
                    "no_overtrade": int(score >= 7),
                    "accepted_loss": int(score >= 6),
                    "entry_reason": "Sample entry reason.",
                    "exit_reason": "Sample exit reason.",
                    "mistake": random.choice(MISTAKES),
                    "lesson": "Write one lesson from this trade.",
                    "notes": "This is sample journal data.",
                    "screenshot_path": "",
                }
            )

    save_deals(pd.DataFrame(rows))

    open_positions = pd.DataFrame(
        [
            {
                "ticket": base_ticket + 1000 + i,
                "time": pd.Timestamp(now - timedelta(hours=i + 1)),
                "symbol": random.choice(SYMBOLS),
                "type": random.choice([0, 1]),
                "volume": random.choice([0.01, 0.03, 0.05]),
                "price_open": round(random.uniform(1.0, 2500.0), 5),
                "price_current": round(random.uniform(1.0, 2500.0), 5),
                "sl": round(random.uniform(1.0, 2500.0), 5),
                "tp": round(random.uniform(1.0, 2500.0), 5),
                "profit": round(random.uniform(-30, 50), 2),
                "magic": 0,
                "comment": "sample open position",
            }
            for i in range(3)
        ]
    )
    save_positions(open_positions)

    for i in range(min(days, 20)):
        d = (now - timedelta(days=i)).date().isoformat()
        upsert_daily_reflection(
            {
                "date": d,
                "mood": random.choice(EMOTIONS),
                "focus_score": random.randint(4, 10),
                "sleep_quality": random.randint(3, 10),
                "stress": random.randint(1, 10),
                "discipline_score": random.randint(4, 10),
                "traded_when_tired": random.choice([0, 1]),
                "followed_daily_loss_limit": random.choice([0, 1]),
                "notes": "Sample daily reflection.",
            }
        )
