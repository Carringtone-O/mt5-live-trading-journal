# MT5 Live Trading Journal

A local, automatically updating MetaTrader 5 trading journal with beautiful charts, closed-trade analytics, open-position tracking, emotional journaling, and discipline scoring.

## What it does

- Connects to your local MT5 terminal.
- Imports account snapshots, open positions, and closed deals.
- Stores everything in a local SQLite database.
- Auto-refreshes the dashboard.
- Tracks emotions, fear/greed/stress, discipline, rule-following, mistakes, and lessons.
- Exports closed trades and journal entries to Excel.

## Important

Your MetaTrader 5 terminal must be installed, open, and logged in on the same PC where you run this dashboard.

## Install

Open Command Prompt or PowerShell inside this folder and run:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## Run

```bash
streamlit run app.py
```

Then your browser will open the dashboard.

## Optional MT5 login configuration

The dashboard can connect to an already-open MT5 terminal without entering credentials. If you want to force a specific terminal path or account login, create this file:

`.streamlit/secrets.toml`

Example:

```toml
[mt5]
path = "C:\\Program Files\\MetaTrader 5\\terminal64.exe"
login = 12345678
password = "your_password"
server = "YourBroker-Server"
```

You can omit login/password/server if your terminal is already logged in.

## Data files

- `journal.db` is your local database.
- `exports/` stores Excel exports.
- `data/screenshots/` can store trade screenshots manually.

## Notes

This is a journal/analytics tool. It does not place trades or modify your MT5 account.

## MT5 sync quick setup

The journal now has an **MT5 connection** tab. Use it like this:

1. Open **MetaTrader 5** on your PC.
2. Log in to your trading account inside MT5.
3. Leave MT5 open.
4. Run the journal using **RUN_JOURNAL.bat**.
5. Open the **MT5 connection** tab.
6. Click **Test MT5 connection**.
7. If it connects, click **Sync now from MT5**.

You can also sync from the left sidebar using **Sync now from MT5**.

Usually, you do **not** need to enter your MT5 login/password in the journal. Leave the MT5 fields blank if your MT5 terminal is already open and logged in. Fill them only if the journal cannot find MT5 automatically or you want to force a specific account.

If automatic detection fails, paste the full path to `terminal64.exe`, for example:

```text
C:\Program Files\MetaTrader 5\terminal64.exe
```

A separate file named `MT5_SYNC_SETUP_GUIDE.txt` is included for step-by-step help.

## Discord alerts

This version can send alerts to a Discord channel using a Discord webhook.

1. In Discord, open your server and choose the channel where you want alerts.
2. Go to **Edit Channel** or **Server Settings** > **Integrations** > **Webhooks**.
3. Create a webhook and copy the webhook URL.
4. Open the journal dashboard and go to the **Discord** tab.
5. Paste the webhook URL, enable alerts, then click **Send test Discord message**.

The webhook URL is private. Do not share it publicly. Anyone who has that URL can post messages to that Discord channel.

Discord alerts included:

- New closed trades imported from MT5
- Optional daily emotional/discipline reflection alert

New trade alerts start from the time Discord is enabled, so your old imported MT5 history will not spam the channel.
