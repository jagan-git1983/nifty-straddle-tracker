"""
Entry point for Railway cron job.
Railway's cron trigger starts this process. The tracker runs from 9 AM
until 3 PM IST, then exits cleanly. Railway restarts it the next weekday.
"""

import asyncio
import logging
import os
from datetime import datetime
import pytz

from tracker import main

IST = pytz.timezone("Asia/Kolkata")
logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)


def is_weekday() -> bool:
    return datetime.now(IST).weekday() < 5  # Mon–Fri


def is_market_holiday() -> bool:
    """
    Extend this with NSE holiday list if needed.
    Currently always returns False (no holidays skipped).
    """
    return False


if __name__ == "__main__":
    now = datetime.now(IST)
    logger.info(f"Process started at {now.strftime('%Y-%m-%d %H:%M:%S')} IST")

    if not is_weekday():
        logger.info("Weekend detected — exiting without tracking.")
        exit(0)

    if is_market_holiday():
        logger.info("Market holiday — exiting without tracking.")
        exit(0)

    logger.info("Weekday confirmed. Starting straddle tracker...")
    asyncio.run(main())
