
import asyncio
import logging
from pathlib import Path

from dotenv import load_dotenv
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# Load environment variables from the project's .env file
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Import the collector after loading environment variables
from collector import collect


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)


async def run_collection():
    try:
        logging.info("Starting Telegram collection")

        await collect()

        logging.info("Telegram collection completed")

    except Exception:
        logging.exception("Telegram collection failed")


async def main():
    scheduler = AsyncIOScheduler(timezone="Europe/Moscow")

    scheduler.add_job(
        run_collection,
        trigger="interval",
        weeks=1,
        id="telegram_collector",
        max_instances=1,
        coalesce=True
    )

    scheduler.start()

    logging.info("Scheduler started")

    # Run the first collection immediately
    await run_collection()

    logging.info("Next collection scheduled in 7 days")

    # Keep the process running
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
