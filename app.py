from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

try:
    from streamlit_autorefresh import st_autorefresh
except Exception:
    st_autorefresh = None

import db
import metrics
import mt5_connector
import discord_notifier

st.set_page_config(
    page_title="MT5 Live Trading Journal",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
.block-container {padding-top: 1.1rem; padding-bottom: 2rem;}
.metric-card {
    border: 1px solid rgba(148, 163, 184, 0.25);
    background: linear-gradient(135deg, rgba(15, 23, 42, 0.92), rgba(17, 24, 39, 0.92));
    border-radius: 18px;
    padding: 18px;
    box-shadow: 0 12px 36px rgba(0, 0, 0, 0.22);
}
.small-muted {color: #94a3b8; font-size: 0.88rem;}
.success-pill {background:#064e3b; color:#bbf7d0; padding:4px 10px; border-radius:999px; font-size:0.82rem;}
.warn-pill {background:#713f12; color:#fef3c7; padding:4px 10px; border-radius:999px; font-size:0.82rem;}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def money(value: Any) -> str:
    try:
        value = float(value)
    except Exception:
        return "0.00"
    return f"{value:,.2f}"


def safe_bool(value: Any) -> bool:
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except Exception:
        pass
    return bool(int(value)) if str(value).strip() not in ["True", "False"] else str(value).strip() == "True"


def get_secret_config() -> dict[str, Any]:
    try:
        if "mt5" in st.secrets:
            return dict(st.secrets["mt5"])
    except Exception:
        pass
    return {}


def get_mt5_config() -> dict[str, Any]:
    """Load MT5 connection settings.

    The dashboard works without credentials when MT5 is already open and logged in.
    Saved settings are only for users who want to force a terminal path or specific login.
    """
    settings = db.get_app_settings()
    secrets_cfg = get_secret_config()

    def pick(saved_key: str, secret_key: str, default: str = "") -> str:
        saved = str(settings.get(saved_key, "") or "").strip()
        if saved:
            return saved
        return str(secrets_cfg.get(secret_key, default) or "").strip()

    login_raw = pick("mt5_login", "login")
    login_value: int | None = None
    if login_raw:
        try:
            login_value = int(login_raw)
        except Exception:
            login_value = None

    return {
        "path": pick("mt5_path", "path"),
        "login": login_value,
        "password": pick("mt5_password", "password"),
        "server": pick("mt5_server", "server"),
    }


def setting_is_true(settings: dict[str, Any], key: str, default: bool = False) -> bool:
    value = str(settings.get(key, str(default))).strip().lower()
    return value in ["1", "true", "yes", "on"]


def discord_settings() -> dict[str, Any]:
    settings = db.get_app_settings()
    return {
        "enabled": setting_is_true(settings, "discord_enabled", False),
        "webhook_url": settings.get("discord_webhook_url", ""),
        "notify_new_trades": setting_is_true(settings, "discord_notify_new_trades", True),
        "notify_daily_reflection": setting_is_true(settings, "discord_notify_daily_reflection", False),
        "enabled_at": settings.get("discord_enabled_at", ""),
    }


@st.cache_data(ttl=3)
def load_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    deals = db.get_deals()
    positions = db.get_positions()
    account = db.get_account_snapshots()
    journal = db.get_journal_entries()
    daily = db.get_daily_reflections()
    return deals, positions, account, journal, daily


def clear_cache() -> None:
    try:
        load_data.clear()
    except Exception:
        pass


def sync_mt5(days: int) -> tuple[bool, str]:
    config = get_mt5_config()
    try:
        existing_tickets = db.get_deal_tickets()
        mt5_connector.connect(
            path=config.get("path"),
            login=config.get("login"),
            password=config.get("password"),
            server=config.get("server"),
        )
        account = mt5_connector.get_account_info()
        deals_df = mt5_connector.get_history_deals(days=days)
        positions_df = mt5_connector.get_open_positions()
        db.save_account_snapshot(account)
        imported_deals = db.save_deals(deals_df)
        imported_positions = db.save_positions(positions_df)
        real_closed = metrics.closed_trade_rows(deals_df) if deals_df is not None and not deals_df.empty else pd.DataFrame()
        db.set_app_settings({
            "last_sync_at": pd.Timestamp.now().isoformat(),
            "last_sync_status": "success",
            "last_sync_message": f"Synced {imported_deals} history deals and {imported_positions} open positions",
        })

        discord_msg = ""
        dcfg = discord_settings()
        if dcfg["enabled"] and dcfg["webhook_url"] and dcfg["notify_new_trades"] and deals_df is not None and not deals_df.empty:
            new_deals = deals_df.copy()
            if "ticket" in new_deals.columns:
                new_deals = new_deals[~new_deals["ticket"].astype(int).isin(existing_tickets)]

            # Alert only for deals imported after Discord was enabled, so first setup does not spam old history.
            enabled_at = pd.to_datetime(dcfg.get("enabled_at"), errors="coerce")
            if "time" in new_deals.columns and not pd.isna(enabled_at):
                new_deals["time"] = pd.to_datetime(new_deals["time"], errors="coerce")
                new_deals = new_deals[new_deals["time"] >= enabled_at]

            if not new_deals.empty:
                closed_new = metrics.closed_trade_rows(new_deals)
                if not closed_new.empty:
                    notified = db.get_notified_deal_tickets()
                    if "ticket" in closed_new.columns:
                        closed_new = closed_new[~closed_new["ticket"].astype(int).isin(notified)]
                    if not closed_new.empty:
                        try:
                            discord_notifier.send_message(dcfg["webhook_url"], discord_notifier.format_trade_alert(closed_new))
                            db.mark_deals_notified([int(x) for x in closed_new["ticket"].dropna().tolist()])
                            discord_msg = f" Discord alert sent for {len(closed_new)} new trade/deal(s)."
                        except Exception as exc:
                            discord_msg = f" Discord alert failed: {exc}"

        clear_cache()
        closed_note = f" Closed-trade rows detected: {len(real_closed)}." if deals_df is not None and not deals_df.empty else " No history deals were returned for this period. Try increasing History days."
        return True, f"Synced successfully: {imported_deals} history deals and {imported_positions} open positions.{closed_note}{discord_msg}"
    except Exception as exc:
        try:
            db.set_app_settings({
                "last_sync_at": pd.Timestamp.now().isoformat(),
                "last_sync_status": "failed",
                "last_sync_message": str(exc),
            })
        except Exception:
            pass
        return False, str(exc)
    finally:
        mt5_connector.shutdown()


def render_header() -> None:
    left, right = st.columns([0.72, 0.28])
    with left:
        st.title("📈 MT5 Live Trading Journal")
        st.caption("Automatic MT5 importing, performance analytics, emotional tracking, and discipline review.")
    with right:
        st.markdown("<div class='small-muted'>This journal reads data only. It does not place trades.</div>", unsafe_allow_html=True)





def render_data_status(prefix: str = "dashboard") -> None:
    status = db.data_status()
    settings = db.get_app_settings()
    last_sync = settings.get("last_sync_at", "")
    last_status = settings.get("last_sync_status", "")
    last_msg = settings.get("last_sync_message", "")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total imported deals", status.get("total_deals", 0))
    c2.metric("Live/MT5 deals", status.get("real_deals", 0))
    c3.metric("Sample deals", status.get("sample_deals", 0))
    c4.metric("Last sync", last_status or "Not synced")

    if last_sync:
        st.caption(f"Last sync time: {last_sync} | {last_msg}")

    if status.get("sample_deals", 0) > 0:
        st.warning(
            "Sample/demo trades are still in the database. If your dashboard looks stuck on sample data, click **Clear sample data** below, then sync from MT5 again."
        )
        cc1, cc2 = st.columns(2)
        with cc1:
            if st.button("Clear sample data", key=f"{prefix}_clear_sample_data_status", use_container_width=True):
                removed = db.delete_sample_data()
                clear_cache()
                st.success(f"Removed {removed} sample/demo row(s). Now click Sync now from MT5.")
                st.rerun()
        with cc2:
            if st.button("Clear sample data and sync MT5", key=f"{prefix}_clear_sample_sync_status", use_container_width=True):
                removed = db.delete_sample_data()
                clear_cache()
                ok, msg = sync_mt5(2000)
                if ok:
                    st.success(f"Removed {removed} sample row(s). {msg}")
                else:
                    st.error(f"Removed {removed} sample row(s), but MT5 sync failed: {msg}")

def render_mt5_connection() -> None:
    st.subheader("MT5 connection")
    st.caption("The easiest connection is: open MetaTrader 5 on this PC, log in to your trading account, then click Test MT5 connection or Sync now.")
    render_data_status("mt5")

    if not mt5_connector.is_mt5_available():
        st.error("The MetaTrader5 Python package is not installed. Run INSTALL.bat, then restart the journal.")
        st.code("pip install MetaTrader5", language="bash")
        return

    cfg = get_mt5_config()

    st.info(
        "You normally do not need to type your MT5 password here. "
        "Leave the boxes empty if your MT5 terminal is already open and logged in. "
        "Use these boxes only if the journal cannot find MT5 automatically or you want to force a specific broker account."
    )

    with st.form("mt5_connection_form"):
        path = st.text_input(
            "MT5 terminal path - optional",
            value=str(cfg.get("path") or ""),
            placeholder=r"Example: C:\Program Files\MetaTrader 5\terminal64.exe",
        )
        c1, c2 = st.columns(2)
        login = c1.text_input("MT5 login/account number - optional", value=str(cfg.get("login") or ""))
        server = c2.text_input("Broker server - optional", value=str(cfg.get("server") or ""), placeholder="Example: BrokerName-Demo")
        password = st.text_input("MT5 password - optional", value=str(cfg.get("password") or ""), type="password")

        b1, b2 = st.columns(2)
        save_settings = b1.form_submit_button("Save MT5 settings", use_container_width=True)
        test_connection = b2.form_submit_button("Test MT5 connection", use_container_width=True)

    if save_settings:
        db.set_app_settings(
            {
                "mt5_path": path.strip(),
                "mt5_login": login.strip(),
                "mt5_password": password.strip(),
                "mt5_server": server.strip(),
            }
        )
        st.success("MT5 settings saved. You can now test the connection or sync trades.")

    if test_connection:
        try:
            login_int = int(login.strip()) if login.strip() else None
        except Exception:
            login_int = None

        try:
            mt5_connector.connect(
                path=path.strip() or None,
                login=login_int,
                password=password.strip() or None,
                server=server.strip() or None,
            )
            info = mt5_connector.get_account_info()
            st.success("Connected to MT5 successfully.")
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Login", str(info.get("login", "")))
            c2.metric("Server", str(info.get("server", "")))
            c3.metric("Balance", money(info.get("balance", 0)))
            c4.metric("Equity", money(info.get("equity", 0)))
            st.dataframe(pd.DataFrame([info]), use_container_width=True, height=180)
        except Exception as exc:
            st.error(f"MT5 connection failed: {exc}")
            st.markdown(
                "Check these: MT5 is installed, MT5 is open, you are logged in, and the broker server name is correct. "
                "If automatic detection fails, paste the full terminal64.exe path above."
            )
        finally:
            mt5_connector.shutdown()

    st.divider()
    st.subheader("Sync trades now")
    history_days = st.slider("History days to import", 7, 2000, 365, step=7, key="mt5_tab_history_days")
    if st.button("Sync now from MT5", key="mt5_tab_sync", use_container_width=True):
        ok, msg = sync_mt5(history_days)
        if ok:
            st.success(msg)
        else:
            st.error(msg)

    st.markdown(
        "**Where imported data appears:** closed trades go to the **Closed trades** tab, "
        "open running trades go to **Open positions**, and account balance/equity snapshots go to **Account**."
    )

    st.divider()
    st.subheader("Fix dashboard stuck on sample data")
    st.write("Use this when the charts still show XAUUSD/EURUSD/GBPUSD/US30/NAS100 sample trades after you have connected MT5.")
    f1, f2 = st.columns(2)
    if f1.button("Clear sample/demo data only", use_container_width=True, key="mt5_clear_sample_only"):
        removed = db.delete_sample_data()
        clear_cache()
        st.success(f"Removed {removed} sample/demo row(s).")
        st.rerun()
    if f2.button("Clear sample data, then sync from MT5", use_container_width=True, key="mt5_clear_then_sync"):
        removed = db.delete_sample_data()
        clear_cache()
        ok, msg = sync_mt5(history_days)
        if ok:
            st.success(f"Removed {removed} sample row(s). {msg}")
        else:
            st.error(f"Removed {removed} sample row(s), but MT5 sync failed: {msg}")


def render_discord_settings() -> None:
    st.subheader("Discord connection")
    st.caption("Use a Discord webhook URL to send journal alerts into one text channel. Keep the webhook URL private.")
    dcfg = discord_settings()

    with st.form("discord_settings_form"):
        enabled = st.checkbox("Enable Discord alerts", value=bool(dcfg["enabled"]))
        webhook_url = st.text_input(
            "Discord webhook URL",
            value=str(dcfg["webhook_url"] or ""),
            type="password",
            placeholder="Paste your Discord webhook URL here",
        )
        notify_new_trades = st.checkbox("Notify when new closed trades are imported", value=bool(dcfg["notify_new_trades"]))
        notify_daily_reflection = st.checkbox("Notify when daily reflection is saved", value=bool(dcfg["notify_daily_reflection"]))
        save_settings = st.form_submit_button("Save Discord settings", use_container_width=True)

    if save_settings:
        old_enabled_at = dcfg.get("enabled_at") or ""
        new_enabled_at = old_enabled_at
        if enabled and not old_enabled_at:
            new_enabled_at = pd.Timestamp.now().isoformat()
        db.set_app_settings(
            {
                "discord_enabled": int(enabled),
                "discord_webhook_url": webhook_url.strip(),
                "discord_notify_new_trades": int(notify_new_trades),
                "discord_notify_daily_reflection": int(notify_daily_reflection),
                "discord_enabled_at": new_enabled_at,
            }
        )
        clear_cache()
        st.success("Discord settings saved.")

    test_col, summary_col = st.columns(2)
    with test_col:
        if st.button("Send test Discord message", use_container_width=True):
            current = discord_settings()
            try:
                discord_notifier.send_message(current["webhook_url"], "✅ MT5 Journal is connected to Discord.")
                st.success("Test message sent to Discord.")
            except Exception as exc:
                st.error(str(exc))
    with summary_col:
        st.info("New trade alerts start from the time you enable Discord, so old imported history is not spammed.")


def render_sidebar() -> None:
    st.sidebar.header("Live sync")
    settings = db.get_app_settings()
    auto_sync = st.sidebar.toggle("Auto-sync with MT5", value=str(settings.get("auto_sync", "true")).lower() != "false")
    refresh_seconds = st.sidebar.slider("Refresh seconds", 5, 300, int(settings.get("refresh_seconds", "30") or 30), step=5)
    history_days = st.sidebar.slider("Import history days", 7, 2000, int(settings.get("history_days", "365") or 365), step=7)

    db.set_app_settings({"auto_sync": str(auto_sync).lower(), "refresh_seconds": refresh_seconds, "history_days": history_days})

    if st_autorefresh is not None:
        st_autorefresh(interval=refresh_seconds * 1000, key="dashboard_refresh")
    else:
        st.sidebar.info("Install streamlit-autorefresh for automatic page refresh.")

    if st.sidebar.button("Sync now from MT5", use_container_width=True):
        ok, msg = sync_mt5(history_days)
        if ok:
            st.sidebar.success(msg)
        else:
            st.sidebar.error(msg)

    if auto_sync:
        ok, msg = sync_mt5(history_days)
        if ok:
            st.sidebar.caption(f"✅ Auto-sync: {msg}")
        else:
            st.sidebar.caption(f"⚠️ Auto-sync failed: {msg}")

    st.sidebar.divider()
    st.sidebar.header("Discord")
    dcfg = discord_settings()
    if dcfg.get("enabled") and dcfg.get("webhook_url"):
        st.sidebar.success("Discord alerts enabled")
    else:
        st.sidebar.warning("Discord not linked")
    with st.sidebar.expander("Quick Discord link"):
        quick_url = st.text_input("Webhook URL", value=str(dcfg.get("webhook_url") or ""), type="password", key="sidebar_discord_url")
        quick_enabled = st.checkbox("Enable alerts", value=bool(dcfg.get("enabled")), key="sidebar_discord_enabled")
        quick_notify = st.checkbox("Notify new closed trades", value=bool(dcfg.get("notify_new_trades")), key="sidebar_discord_notify")
        if st.button("Save Discord link", key="sidebar_save_discord", use_container_width=True):
            enabled_at = dcfg.get("enabled_at") or (pd.Timestamp.now().isoformat() if quick_enabled else "")
            db.set_app_settings({
                "discord_enabled": int(quick_enabled),
                "discord_webhook_url": quick_url.strip(),
                "discord_notify_new_trades": int(quick_notify),
                "discord_notify_daily_reflection": int(dcfg.get("notify_daily_reflection", False)),
                "discord_enabled_at": enabled_at,
            })
            st.success("Discord link saved.")
        if st.button("Send Discord test", key="sidebar_test_discord", use_container_width=True):
            try:
                discord_notifier.send_message(quick_url, "✅ MT5 Journal is connected to Discord.")
                st.success("Test sent.")
            except Exception as exc:
                st.error(str(exc))

    st.sidebar.divider()
    st.sidebar.header("Sample/demo data")
    status = db.data_status()
    st.sidebar.caption(f"Sample deals: {status.get('sample_deals', 0)} | Live/MT5 deals: {status.get('real_deals', 0)}")
    if st.sidebar.button("Clear sample data", use_container_width=True):
        removed = db.delete_sample_data()
        clear_cache()
        st.sidebar.success(f"Removed {removed} sample row(s).")
        st.rerun()
    if st.sidebar.button("Reset all trade data", use_container_width=True, type="secondary"):
        db.clear_trade_data_keep_settings()
        clear_cache()
        st.sidebar.success("Cleared trades, positions, account snapshots, journal notes and daily reflections. Settings were kept.")
        st.rerun()
    if st.sidebar.button("Load sample data", use_container_width=True):
        from sample_data import create_sample_data

        create_sample_data()
        clear_cache()
        st.sidebar.success("Sample journal data loaded.")

    st.sidebar.divider()
    if st.sidebar.button("Export Excel report", use_container_width=True):
        export_path = db.export_to_excel()
        st.sidebar.success(f"Export created: {export_path.name}")

def render_kpis(deals: pd.DataFrame, account: pd.DataFrame, positions: pd.DataFrame, journal: pd.DataFrame) -> None:
    summary = metrics.performance_summary(deals)
    discipline = metrics.discipline_summary(journal)

    latest_account = account.tail(1).iloc[0].to_dict() if not account.empty else {}
    open_profit = pd.to_numeric(positions.get("profit", pd.Series(dtype=float)), errors="coerce").fillna(0).sum() if not positions.empty else 0
    open_count = int(len(positions)) if positions is not None and not positions.empty else 0
    currency = latest_account.get("currency", "") or ""

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Balance", f"{money(latest_account.get('balance', 0))} {currency}".strip())
    c2.metric("Equity", money(latest_account.get("equity", 0)))
    c3.metric("Floating P/L", money(open_profit), delta=f"{open_count} open")
    c4.metric("Net closed P/L", money(summary["net_profit"]))
    c5.metric("Closed trades", int(summary["total_trades"]))
    c6.metric("Win rate", f"{summary['win_rate']:.1f}%")

    c7, c8, c9, c10 = st.columns(4)
    pf = summary["profit_factor"]
    c7.metric("Profit factor", "∞" if pf == float("inf") else f"{pf:.2f}")
    c8.metric("Max drawdown", money(summary["max_drawdown"]))
    c9.metric("Avg discipline", f"{discipline['avg_discipline']:.1f}/10")
    c10.metric("Journaled trades", int(discipline["journaled_trades"]))

    if positions is not None and not positions.empty:
        pos_preview = positions.copy()
        for col in ["profit", "volume", "price_open", "price_current"]:
            if col in pos_preview.columns:
                pos_preview[col] = pd.to_numeric(pos_preview[col], errors="coerce")
        cols = [c for c in ["symbol", "type", "volume", "price_open", "price_current", "profit"] if c in pos_preview.columns]
        with st.expander("Live open positions / floating P&L", expanded=True):
            st.dataframe(pos_preview[cols], use_container_width=True, height=180)
    else:
        st.caption("Floating P/L will show here when MT5 has open positions and sync succeeds.")


def render_dashboard(deals: pd.DataFrame, positions: pd.DataFrame, account: pd.DataFrame, journal: pd.DataFrame) -> None:
    render_data_status("dashboard")
    render_kpis(deals, account, positions, journal)
    closed = metrics.closed_trade_rows(deals)
    merged = metrics.merge_journal_with_trades(deals, journal)

    if closed.empty:
        st.info("No imported trades yet. Click **Sync now from MT5** or load sample data from the sidebar.")
        return

    top_left, top_right = st.columns([0.62, 0.38])
    with top_left:
        fig = px.line(closed, x="time", y="cumulative_profit", title="Equity curve from closed trades", markers=True)
        fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
        st.plotly_chart(fig, use_container_width=True)
    with top_right:
        daily = metrics.daily_pnl(deals)
        fig = px.bar(daily, x="date", y="net_profit", title="Daily profit/loss")
        fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
        st.plotly_chart(fig, use_container_width=True)

    c1, c2 = st.columns(2)
    with c1:
        sym = metrics.symbol_pnl(deals)
        if not sym.empty:
            fig = px.bar(sym, x="net_profit", y="symbol", orientation="h", title="P/L by symbol")
            fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
            st.plotly_chart(fig, use_container_width=True)
    with c2:
        if not merged.empty and "discipline_score" in merged.columns:
            fig = px.scatter(
                merged,
                x="discipline_score",
                y="net_profit",
                color="emotion_before" if "emotion_before" in merged.columns else None,
                hover_data=["symbol", "time", "strategy", "mistake"],
                title="Discipline score vs P/L",
            )
            fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Add journal entries to unlock the discipline vs P/L chart.")

    if not journal.empty:
        c3, c4 = st.columns(2)
        with c3:
            emo = journal["emotion_before"].fillna("Unknown").value_counts().reset_index()
            emo.columns = ["emotion_before", "count"]
            fig = px.pie(emo, names="emotion_before", values="count", title="Emotion before trades")
            fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
            st.plotly_chart(fig, use_container_width=True)
        with c4:
            if "mistake" in journal.columns:
                mistakes = journal["mistake"].replace("", "None").fillna("None").value_counts().head(10).reset_index()
                mistakes.columns = ["mistake", "count"]
                fig = px.bar(mistakes, x="count", y="mistake", orientation="h", title="Most common mistakes")
                fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
                st.plotly_chart(fig, use_container_width=True)


def render_trades(deals: pd.DataFrame, journal: pd.DataFrame) -> None:
    closed = metrics.closed_trade_rows(deals)
    if closed.empty:
        st.info("No trades yet.")
        return

    symbols = sorted([s for s in closed.get("symbol", pd.Series(dtype=str)).dropna().unique()])
    selected_symbols = st.multiselect("Filter symbols", symbols, default=symbols)
    if selected_symbols:
        closed = closed[closed["symbol"].isin(selected_symbols)]

    show_cols = [c for c in ["time", "symbol", "volume", "price", "profit", "commission", "swap", "fee", "net_profit", "trade_key", "comment"] if c in closed.columns]
    st.dataframe(closed[show_cols].sort_values("time", ascending=False), use_container_width=True, height=520)

    if not journal.empty:
        st.subheader("Trades with journal entries")
        merged = metrics.merge_journal_with_trades(deals, journal)
        if not merged.empty:
            cols = [c for c in ["time", "symbol", "net_profit", "strategy", "setup", "emotion_before", "emotion_after", "discipline_score", "mistake", "lesson"] if c in merged.columns]
            st.dataframe(merged[cols].sort_values("time", ascending=False), use_container_width=True)


def render_positions(positions: pd.DataFrame) -> None:
    if positions.empty:
        st.info("No open positions imported.")
        return
    cols = [c for c in ["captured_at", "time", "symbol", "type", "volume", "price_open", "price_current", "sl", "tp", "profit", "comment"] if c in positions.columns]
    st.dataframe(positions[cols], use_container_width=True, height=400)

    if "profit" in positions.columns:
        fig = px.bar(positions, x="symbol", y="profit", title="Floating P/L by open position", hover_data=cols)
        fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
        st.plotly_chart(fig, use_container_width=True)


def render_journal_form(deals: pd.DataFrame, journal: pd.DataFrame) -> None:
    closed = metrics.closed_trade_rows(deals)
    if closed.empty:
        st.info("Import trades first, then you can attach emotional and discipline notes to each trade.")
        return

    closed = closed.sort_values("time", ascending=False).copy()
    closed["display"] = (
        closed["time"].dt.strftime("%Y-%m-%d %H:%M")
        + " | "
        + closed.get("symbol", "").astype(str)
        + " | P/L "
        + closed["net_profit"].round(2).astype(str)
        + " | key "
        + closed["trade_key"].astype(str)
    )
    selected_display = st.selectbox("Choose trade to journal", closed["display"].tolist())
    selected = closed[closed["display"] == selected_display].iloc[0]
    trade_key = str(selected["trade_key"])

    existing = {}
    if not journal.empty and "trade_key" in journal.columns:
        match = journal[journal["trade_key"].astype(str) == trade_key]
        if not match.empty:
            existing = match.iloc[0].to_dict()

    st.markdown(f"### Journal for {selected.get('symbol', '')} — P/L {money(selected.get('net_profit', 0))}")

    with st.form("journal_form", clear_on_submit=False):
        a, b, c, d = st.columns(4)
        strategy = a.text_input("Strategy", value=str(existing.get("strategy") or ""), placeholder="e.g. Breakout, SMC, Pullback")
        setup = b.text_input("Setup grade", value=str(existing.get("setup") or ""), placeholder="A+, A, B, C")
        session = c.selectbox("Session", ["", "Asian", "London", "New York", "London/New York overlap"], index=["", "Asian", "London", "New York", "London/New York overlap"].index(existing.get("session")) if existing.get("session") in ["", "Asian", "London", "New York", "London/New York overlap"] else 0)
        timeframe = d.selectbox("Timeframe", ["", "M1", "M5", "M15", "M30", "H1", "H4", "D1"], index=["", "M1", "M5", "M15", "M30", "H1", "H4", "D1"].index(existing.get("timeframe")) if existing.get("timeframe") in ["", "M1", "M5", "M15", "M30", "H1", "H4", "D1"] else 0)

        emotions = ["", "Calm", "Focused", "Confident", "Anxious", "Fearful", "Greedy", "Impatient", "Angry", "Tired", "Revengeful"]
        e1, e2 = st.columns(2)
        emotion_before = e1.selectbox("Emotion before entry", emotions, index=emotions.index(existing.get("emotion_before")) if existing.get("emotion_before") in emotions else 0)
        emotion_after = e2.selectbox("Emotion after exit", emotions, index=emotions.index(existing.get("emotion_after")) if existing.get("emotion_after") in emotions else 0)

        s1, s2, s3, s4, s5, s6 = st.columns(6)
        confidence = s1.slider("Confidence", 1, 10, int(existing.get("confidence") or 5))
        fear = s2.slider("Fear", 1, 10, int(existing.get("fear") or 5))
        greed = s3.slider("Greed", 1, 10, int(existing.get("greed") or 5))
        stress = s4.slider("Stress", 1, 10, int(existing.get("stress") or 5))
        patience = s5.slider("Patience", 1, 10, int(existing.get("patience") or 5))
        discipline_score = s6.slider("Discipline", 1, 10, int(existing.get("discipline_score") or 5))

        st.write("Discipline checklist")
        r1, r2, r3 = st.columns(3)
        followed_plan = r1.checkbox("Followed trading plan", value=safe_bool(existing.get("followed_plan")))
        waited_for_setup = r1.checkbox("Waited for proper setup", value=safe_bool(existing.get("waited_for_setup")))
        risk_reward_ok = r1.checkbox("Risk/reward was acceptable", value=safe_bool(existing.get("risk_reward_ok")))
        used_stop_loss = r2.checkbox("Used stop loss", value=safe_bool(existing.get("used_stop_loss")))
        did_not_move_sl = r2.checkbox("Did not move SL badly", value=safe_bool(existing.get("did_not_move_sl")))
        respected_risk = r2.checkbox("Respected risk size", value=safe_bool(existing.get("respected_risk")))
        no_revenge_trade = r3.checkbox("No revenge trade", value=safe_bool(existing.get("no_revenge_trade")))
        no_overtrade = r3.checkbox("No overtrading", value=safe_bool(existing.get("no_overtrade")))
        accepted_loss = r3.checkbox("Accepted loss calmly", value=safe_bool(existing.get("accepted_loss")))

        entry_reason = st.text_area("Entry reason", value=str(existing.get("entry_reason") or ""), height=90)
        exit_reason = st.text_area("Exit reason", value=str(existing.get("exit_reason") or ""), height=90)
        mistake = st.text_input("Main mistake", value=str(existing.get("mistake") or ""), placeholder="e.g. Entered early, moved SL, overtraded")
        lesson = st.text_area("Lesson learned", value=str(existing.get("lesson") or ""), height=90)
        notes = st.text_area("Extra notes", value=str(existing.get("notes") or ""), height=120)
        screenshot_path = str(existing.get("screenshot_path") or "")
        uploaded = st.file_uploader("Optional trade screenshot", type=["png", "jpg", "jpeg"])

        submitted = st.form_submit_button("Save journal entry", use_container_width=True)

    if submitted:
        if uploaded is not None:
            suffix = Path(uploaded.name).suffix.lower()
            screenshot_file = db.SCREENSHOT_DIR / f"trade_{trade_key}{suffix}"
            screenshot_file.write_bytes(uploaded.getbuffer())
            screenshot_path = str(screenshot_file)

        db.upsert_journal_entry(
            {
                "trade_key": trade_key,
                "strategy": strategy,
                "setup": setup,
                "session": session,
                "timeframe": timeframe,
                "emotion_before": emotion_before,
                "emotion_after": emotion_after,
                "confidence": confidence,
                "fear": fear,
                "greed": greed,
                "stress": stress,
                "patience": patience,
                "discipline_score": discipline_score,
                "followed_plan": int(followed_plan),
                "waited_for_setup": int(waited_for_setup),
                "risk_reward_ok": int(risk_reward_ok),
                "used_stop_loss": int(used_stop_loss),
                "did_not_move_sl": int(did_not_move_sl),
                "respected_risk": int(respected_risk),
                "no_revenge_trade": int(no_revenge_trade),
                "no_overtrade": int(no_overtrade),
                "accepted_loss": int(accepted_loss),
                "entry_reason": entry_reason,
                "exit_reason": exit_reason,
                "mistake": mistake,
                "lesson": lesson,
                "notes": notes,
                "screenshot_path": screenshot_path,
            }
        )
        clear_cache()
        st.success("Journal entry saved.")

    if screenshot_path and Path(screenshot_path).exists():
        st.image(screenshot_path, caption="Saved trade screenshot", use_container_width=True)


def render_daily_reflection(daily: pd.DataFrame) -> None:
    st.subheader("Daily emotional and discipline reflection")
    today = pd.Timestamp.now().date().isoformat()
    existing = {}
    if not daily.empty:
        match = daily[daily["date"] == today]
        if not match.empty:
            existing = match.iloc[0].to_dict()

    with st.form("daily_reflection_form"):
        c1, c2, c3, c4, c5 = st.columns(5)
        date = c1.date_input("Date", value=pd.to_datetime(existing.get("date") or today).date())
        mood_options = ["", "Calm", "Focused", "Confident", "Anxious", "Greedy", "Fearful", "Tired", "Angry", "Disciplined"]
        mood = c2.selectbox("Overall mood", mood_options, index=mood_options.index(existing.get("mood")) if existing.get("mood") in mood_options else 0)
        focus_score = c3.slider("Focus", 1, 10, int(existing.get("focus_score") or 5))
        sleep_quality = c4.slider("Sleep quality", 1, 10, int(existing.get("sleep_quality") or 5))
        stress = c5.slider("Stress", 1, 10, int(existing.get("stress") or 5))
        c6, c7, c8 = st.columns(3)
        discipline_score = c6.slider("Daily discipline", 1, 10, int(existing.get("discipline_score") or 5))
        traded_when_tired = c7.checkbox("I traded while tired", value=safe_bool(existing.get("traded_when_tired")))
        followed_daily_loss_limit = c8.checkbox("I followed daily loss limit", value=safe_bool(existing.get("followed_daily_loss_limit")))
        notes = st.text_area("Daily notes", value=str(existing.get("notes") or ""), height=100)
        save = st.form_submit_button("Save daily reflection", use_container_width=True)

    if save:
        reflection_data = {
            "date": date.isoformat(),
            "mood": mood,
            "focus_score": focus_score,
            "sleep_quality": sleep_quality,
            "stress": stress,
            "discipline_score": discipline_score,
            "traded_when_tired": int(traded_when_tired),
            "followed_daily_loss_limit": int(followed_daily_loss_limit),
            "notes": notes,
        }
        db.upsert_daily_reflection(reflection_data)
        dcfg = discord_settings()
        if dcfg["enabled"] and dcfg["webhook_url"] and dcfg["notify_daily_reflection"]:
            try:
                discord_notifier.send_message(dcfg["webhook_url"], discord_notifier.format_daily_reflection_alert(reflection_data))
                st.success("Daily reflection saved and sent to Discord.")
            except Exception as exc:
                st.warning(f"Daily reflection saved, but Discord notification failed: {exc}")
        else:
            st.success("Daily reflection saved.")
        clear_cache()

    if not daily.empty:
        st.subheader("Reflection history")
        st.dataframe(daily, use_container_width=True, height=320)
        hist = daily.copy()
        for col in ["focus_score", "sleep_quality", "stress", "discipline_score"]:
            hist[col] = pd.to_numeric(hist[col], errors="coerce")
        hist = hist.sort_values("date")
        fig = px.line(hist, x="date", y=["focus_score", "sleep_quality", "stress", "discipline_score"], title="Daily mindset trend")
        fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
        st.plotly_chart(fig, use_container_width=True)


def render_account(account: pd.DataFrame) -> None:
    if account.empty:
        st.info("No account snapshots yet.")
        return
    st.dataframe(account.sort_values("captured_at", ascending=False), use_container_width=True, height=350)
    plot_df = account.copy()
    plot_df["captured_at"] = pd.to_datetime(plot_df["captured_at"], errors="coerce")
    for col in ["balance", "equity"]:
        plot_df[col] = pd.to_numeric(plot_df[col], errors="coerce")
    fig = px.line(plot_df, x="captured_at", y=["balance", "equity"], title="Balance and equity snapshots")
    fig.update_layout(height=420, margin=dict(l=10, r=10, t=55, b=10))
    st.plotly_chart(fig, use_container_width=True)


def render_export_download() -> None:
    st.subheader("Export")
    if st.button("Create Excel export", use_container_width=True):
        path = db.export_to_excel()
        st.success(f"Created {path.name}")
        st.download_button(
            "Download export",
            data=path.read_bytes(),
            file_name=path.name,
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )


def main() -> None:
    db.init_db()
    render_sidebar()
    render_header()

    deals, positions, account, journal, daily = load_data()

    tab_dashboard, tab_connections, tab_trades, tab_journal, tab_daily, tab_positions, tab_account, tab_export = st.tabs(
        ["Dashboard", "Connections", "Closed trades", "Trade journal", "Daily tracker", "Open positions", "Account", "Export"]
    )

    with tab_dashboard:
        render_dashboard(deals, positions, account, journal)
    with tab_connections:
        st.header("Connections")
        st.info("This is the main linking page. Connect MT5 at the top, then connect Discord below it.")
        render_mt5_connection()
        st.divider()
        render_discord_settings()
    with tab_trades:
        render_trades(deals, journal)
    with tab_journal:
        render_journal_form(deals, journal)
    with tab_daily:
        render_daily_reflection(daily)
    with tab_positions:
        render_positions(positions)
    with tab_account:
        render_account(account)
    with tab_export:
        render_export_download()


if __name__ == "__main__":
    main()
