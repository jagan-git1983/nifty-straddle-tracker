# Nifty Straddle Tracker

Monitors the Nifty ATM straddle premium every minute during market hours and sends Telegram alerts when the premium moves significantly from the session baseline.

## Alert Logic

| Session | Hours (IST) | Alert Threshold |
|---------|-------------|-----------------|
| Morning | 09:00–12:00 | ±10% from 9 AM baseline |
| Afternoon | 12:00–15:00 | ±20% from 12 PM baseline |

A new baseline is set at the start of each session. Alerts have a 5-minute cooldown to prevent spam. A session summary is sent at 12 PM and 3 PM.

---

## Quick Setup

### 1. Create a Telegram Bot

1. Open Telegram → search **@BotFather** → `/newbot`
2. Follow prompts, copy the **bot token**
3. Send any message to your new bot
4. Visit `https://api.telegram.org/bot<TOKEN>/getUpdates`
5. Copy the `id` value under `chat` — that's your **chat ID**

### 2. Get Dhan API Credentials

1. Log in at [dhanhq.co](https://dhanhq.co)
2. Go to **My Account → API Access**
3. Copy your **Client ID** and generate an **Access Token**

### 3. Deploy to Railway

#### Option A — GitHub (recommended)

```bash
# 1. Push this repo to GitHub
git init
git add .
git commit -m "initial commit"
git remote add origin https://github.com/YOUR_USERNAME/nifty-straddle-tracker.git
git push -u origin main

# 2. Go to railway.app → New Project → Deploy from GitHub repo
# 3. Select your repo — Railway auto-detects the Dockerfile
```

#### Option B — Railway CLI

```bash
npm install -g @railway/cli
railway login
railway init
railway up
```

### 4. Set Environment Variables in Railway

In your Railway project → **Variables** tab, add:

```
DHAN_CLIENT_ID          = your_dhan_client_id
DHAN_ACCESS_TOKEN       = your_dhan_access_token
TELEGRAM_BOT_TOKEN      = your_telegram_bot_token
TELEGRAM_CHAT_ID        = your_telegram_chat_id
ALERT_THRESHOLD_MORNING = 10
ALERT_THRESHOLD_AFTERNOON = 20
POLL_INTERVAL_SECONDS   = 60
ALERT_COOLDOWN_SECONDS  = 300
```

### 5. Configure the Cron Schedule

The `railway.toml` already contains:

```toml
[deploy]
cronSchedule = "30 3 * * 1-5"
```

This runs at **03:30 UTC = 09:00 IST**, Monday–Friday. Railway will start the container, the tracker runs until 3 PM IST, then exits cleanly.

> **Verify your UTC offset**: India is UTC+5:30, so 9:00 AM IST = 3:30 AM UTC.
> If Railway uses a different timezone, adjust accordingly.

---

## How It Works

```
09:00 IST  → Container starts (Railway cron)
             Tracker fetches Nifty spot → calculates ATM
             Sets morning baseline (first straddle reading)
             Sends startup message to Telegram

Every 60s  → Fetch spot + option chain
             Calculate straddle = CE LTP + PE LTP
             Check % change from session baseline
             If |change| ≥ threshold → send Telegram alert (with cooldown)

12:00 IST  → Send morning session summary
             Set afternoon baseline (first post-noon reading)

15:00 IST  → Send afternoon session summary + shutdown message
             Process exits → Railway container stops
```

---

## Telegram Message Examples

**Startup**
```
🟢 Nifty Straddle Tracker Started
📅 Session: 16 Apr 2026
⏰ Monitoring 09:00 – 15:00 IST
📊 Alerts: ≥10% (09–12) | ≥20% (12–15)
```

**Alert**
```
⚠️ Straddle Alert — 📈 SPIKE

🕐 Time: 10:32:14 IST (09:00–12:00)
📍 Nifty Spot: 24,312.50
🎯 ATM Strike: 24,300

💰 Straddle Premium
  Baseline: ₹245.00
  Current:  ₹272.15
  Change:   +11.08%

📋 CE LTP: ₹138.20 | PE LTP: ₹133.95
📆 Expiry: 2026-04-17
```

**Session Summary**
```
📊 Session Summary — 09:00–12:00

  Open:  ₹245.00
  High:  ₹278.50
  Low:   ₹231.20
  Close: ₹258.75
  Net:   +5.61%
```

---

## Local Testing

```bash
pip install -r requirements.txt

cp .env.example .env
# Fill in your credentials in .env

export $(cat .env | xargs)
python app/main.py
```

---

## Customisation

| Variable | Default | Description |
|----------|---------|-------------|
| `ALERT_THRESHOLD_MORNING` | 10 | % move to trigger morning alert |
| `ALERT_THRESHOLD_AFTERNOON` | 20 | % move to trigger afternoon alert |
| `POLL_INTERVAL_SECONDS` | 60 | How often to query Dhan API |
| `ALERT_COOLDOWN_SECONDS` | 300 | Min gap between alerts (per session) |

To add NSE market holidays, edit the `is_market_holiday()` function in `app/main.py`.
