"""
Nifty Straddle Tracker
Fetches ATM straddle price from Dhan API and sends Telegram alerts
on significant premium moves during market hours.
"""

import os
import logging
import asyncio
from datetime import datetime, date, timedelta
import httpx
import pytz

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

IST = pytz.timezone("Asia/Kolkata")

DHAN_BASE_URL = "https://api.dhan.co"
NIFTY_SECURITY_ID = "13"
NIFTY_SEGMENT = "IDX_I"

ALERT_THRESHOLD_MORNING = float(os.getenv("ALERT_THRESHOLD_MORNING", "10"))   # 9am–12pm
ALERT_THRESHOLD_AFTERNOON = float(os.getenv("ALERT_THRESHOLD_AFTERNOON", "20"))  # 12pm–3pm

POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "60"))


class DhanClient:
    def __init__(self, client_id: str, access_token: str):
        self.client_id = client_id
        self.access_token = access_token
        self.headers = {
            "Content-Type": "application/json",
            "access-token": access_token,
            "client-id": client_id,
        }

    async def get_nifty_spot(self) -> float | None:
        url = f"{DHAN_BASE_URL}/v2/marketfeed/ltp"
        payload = {"NSE_EQ": [NIFTY_SECURITY_ID]}
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=payload, headers=self.headers)
            resp.raise_for_status()
            data = resp.json()
            return data["data"]["NSE_EQ"][NIFTY_SECURITY_ID]["last_price"]

    def _get_expiry(self) -> str:
        """Return nearest Thursday expiry in YYYY-MM-DD format."""
        today = date.today()
        days_ahead = (3 - today.weekday()) % 7  # 3 = Thursday
        if days_ahead == 0:
            days_ahead = 7
        expiry = today + timedelta(days=days_ahead)
        return expiry.strftime("%Y-%m-%d")

    async def get_option_chain(self, expiry: str | None = None) -> dict | None:
        expiry = expiry or self._get_expiry()
        url = f"{DHAN_BASE_URL}/v2/optionchain"
        payload = {
            "UnderlyingScrip": int(NIFTY_SECURITY_ID),
            "UnderlyingSeg": NIFTY_SEGMENT,
            "Expiry": expiry,
        }
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(url, json=payload, headers=self.headers)
            resp.raise_for_status()
            return resp.json()

    async def get_atm_straddle(self) -> dict | None:
        """Return ATM strike, CE LTP, PE LTP, and combined premium."""
        spot = await self.get_nifty_spot()
        if spot is None:
            return None

        atm = round(spot / 50) * 50
        chain = await self.get_option_chain()
        if chain is None:
            return None

        oc = chain.get("data", {}).get("oc", {})
        atm_data = oc.get(str(atm)) or oc.get(atm)
        if atm_data is None:
            logger.warning(f"ATM strike {atm} not found in option chain. Available: {list(oc.keys())[:5]}")
            return None

        ce_ltp = atm_data.get("ce", {}).get("last_price", 0)
        pe_ltp = atm_data.get("pe", {}).get("last_price", 0)
        straddle = ce_ltp + pe_ltp

        return {
            "spot": round(spot, 2),
            "atm": atm,
            "ce_ltp": round(ce_ltp, 2),
            "pe_ltp": round(pe_ltp, 2),
            "straddle": round(straddle, 2),
            "expiry": self._get_expiry(),
            "timestamp": datetime.now(IST).strftime("%H:%M:%S"),
        }


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

    async def send(self, message: str) -> bool:
        url = f"{self.base_url}/sendMessage"
        payload = {
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML",
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(url, json=payload)
            if resp.status_code == 200:
                logger.info("Telegram alert sent.")
                return True
            else:
                logger.error(f"Telegram send failed: {resp.status_code} {resp.text}")
                return False

    async def send_startup(self, session_date: str):
        msg = (
            f"🟢 <b>Nifty Straddle Tracker Started</b>\n"
            f"📅 Session: {session_date}\n"
            f"⏰ Monitoring 09:00 – 15:00 IST\n"
            f"📊 Alerts: ≥{ALERT_THRESHOLD_MORNING}% (09–12) | ≥{ALERT_THRESHOLD_AFTERNOON}% (12–15)"
        )
        await self.send(msg)

    async def send_alert(self, data: dict, baseline: float, current: float, pct_change: float, session: str):
        direction = "📈 SPIKE" if pct_change > 0 else "📉 DROP"
        sign = "+" if pct_change > 0 else ""
        msg = (
            f"⚠️ <b>Straddle Alert — {direction}</b>\n\n"
            f"🕐 Time: {data['timestamp']} IST ({session})\n"
            f"📍 Nifty Spot: <b>{data['spot']:,.2f}</b>\n"
            f"🎯 ATM Strike: <b>{data['atm']:,}</b>\n\n"
            f"💰 <b>Straddle Premium</b>\n"
            f"  Baseline: ₹{baseline:.2f}\n"
            f"  Current:  ₹{current:.2f}\n"
            f"  Change:   <b>{sign}{pct_change:.2f}%</b>\n\n"
            f"📋 CE LTP: ₹{data['ce_ltp']:.2f} | PE LTP: ₹{data['pe_ltp']:.2f}\n"
            f"📆 Expiry: {data['expiry']}"
        )
        await self.send(msg)

    async def send_session_summary(self, session: str, baseline: float, final: float, high: float, low: float):
        net_chg = ((final - baseline) / baseline * 100) if baseline else 0
        sign = "+" if net_chg > 0 else ""
        msg = (
            f"📊 <b>Session Summary — {session}</b>\n\n"
            f"  Open:  ₹{baseline:.2f}\n"
            f"  High:  ₹{high:.2f}\n"
            f"  Low:   ₹{low:.2f}\n"
            f"  Close: ₹{final:.2f}\n"
            f"  Net:   <b>{sign}{net_chg:.2f}%</b>"
        )
        await self.send(msg)

    async def send_shutdown(self):
        msg = "🔴 <b>Nifty Straddle Tracker</b> — Market closed. Session ended."
        await self.send(msg)


def get_session(now: datetime) -> str | None:
    """Return 'morning', 'afternoon', or None if outside tracking window."""
    h, m = now.hour, now.minute
    if 9 <= h < 12:
        return "morning"
    if 12 <= h < 15:
        return "afternoon"
    return None


def get_threshold(session: str) -> float:
    if session == "morning":
        return ALERT_THRESHOLD_MORNING
    return ALERT_THRESHOLD_AFTERNOON


class StraddleTracker:
    def __init__(self, dhan: DhanClient, telegram: TelegramNotifier):
        self.dhan = dhan
        self.telegram = telegram

        self.session_baseline: dict[str, float | None] = {"morning": None, "afternoon": None}
        self.session_high: dict[str, float] = {"morning": 0, "afternoon": 0}
        self.session_low: dict[str, float] = {"morning": float("inf"), "afternoon": float("inf")}
        self.session_final: dict[str, float | None] = {"morning": None, "afternoon": None}

        self.last_alert_pct: dict[str, float] = {"morning": 0, "afternoon": 0}
        self.alert_cooldown_seconds = int(os.getenv("ALERT_COOLDOWN_SECONDS", "300"))
        self.last_alert_time: dict[str, datetime | None] = {"morning": None, "afternoon": None}

        self.prev_session: str | None = None

    async def run(self):
        today_str = date.today().strftime("%d %b %Y")
        logger.info(f"Tracker started for {today_str}")
        await self.telegram.send_startup(today_str)

        while True:
            now = datetime.now(IST)
            session = get_session(now)

            if session is None:
                if now.hour >= 15:
                    await self._finalize_day()
                    break
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                continue

            if self.prev_session and self.prev_session != session:
                await self._on_session_change(self.prev_session)

            self.prev_session = session

            try:
                data = await self.dhan.get_atm_straddle()
                if data is None:
                    logger.warning("No data returned, retrying...")
                    await asyncio.sleep(30)
                    continue

                premium = data["straddle"]
                logger.info(f"[{session}] Spot={data['spot']} ATM={data['atm']} Straddle=₹{premium:.2f}")

                if self.session_baseline[session] is None:
                    self.session_baseline[session] = premium
                    logger.info(f"[{session}] Baseline set: ₹{premium:.2f}")

                self.session_high[session] = max(self.session_high[session], premium)
                self.session_low[session] = min(self.session_low[session], premium)
                self.session_final[session] = premium

                baseline = self.session_baseline[session]
                if baseline and baseline > 0:
                    pct_change = (premium - baseline) / baseline * 100
                    threshold = get_threshold(session)

                    if abs(pct_change) >= threshold:
                        await self._maybe_send_alert(data, baseline, premium, pct_change, session, now)

            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error: {e.response.status_code} — {e.response.text[:200]}")
            except Exception as e:
                logger.exception(f"Unexpected error: {e}")

            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    async def _maybe_send_alert(self, data, baseline, current, pct_change, session, now):
        """Send alert with cooldown so we don't spam."""
        last = self.last_alert_time[session]
        elapsed = (now - last).total_seconds() if last else float("inf")

        if elapsed < self.alert_cooldown_seconds:
            logger.info(f"Alert suppressed (cooldown {self.alert_cooldown_seconds}s, elapsed {elapsed:.0f}s)")
            return

        session_label = "09:00–12:00" if session == "morning" else "12:00–15:00"
        await self.telegram.send_alert(data, baseline, current, pct_change, session_label)
        self.last_alert_time[session] = now

    async def _on_session_change(self, finished_session: str):
        label = "09:00–12:00" if finished_session == "morning" else "12:00–15:00"
        baseline = self.session_baseline[finished_session]
        final = self.session_final[finished_session]
        high = self.session_high[finished_session]
        low = self.session_low[finished_session]
        if baseline and final:
            await self.telegram.send_session_summary(label, baseline, final, high, low)

    async def _finalize_day(self):
        for session in ["morning", "afternoon"]:
            baseline = self.session_baseline[session]
            final = self.session_final[session]
            high = self.session_high[session]
            low = self.session_low[session]
            if baseline and final:
                label = "09:00–12:00" if session == "morning" else "12:00–15:00"
                await self.telegram.send_session_summary(label, baseline, final, high, low)
        await self.telegram.send_shutdown()
        logger.info("Tracker finished for the day.")


async def main():
    client_id = os.environ["DHAN_CLIENT_ID"]
    access_token = os.environ["DHAN_ACCESS_TOKEN"]
    bot_token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]

    dhan = DhanClient(client_id, access_token)
    telegram = TelegramNotifier(bot_token, chat_id)
    tracker = StraddleTracker(dhan, telegram)
    await tracker.run()


if __name__ == "__main__":
    asyncio.run(main())
