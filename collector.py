"""Read public Telegram channel posts and emit the project's RawItem contract."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.types import MessageEntityTextUrl, MessageEntityUrl

load_dotenv()

CHANNEL = os.getenv("TELEGRAM_CHANNEL", "freetasks").lstrip("@")
SESSION = os.getenv("TELEGRAM_SESSION", "telegram_reader")
STATE_FILE = Path(os.getenv("TELEGRAM_STATE_FILE", "telegram_state.json"))
OUTPUT_FILE = Path(os.getenv("TELEGRAM_OUTPUT", "telegram_raw.jsonl"))
BATCH_SIZE = int(os.getenv("TELEGRAM_BATCH_SIZE", "200"))

# Match the post heading, not the whole body. Long vacancy descriptions often
# mention "IT" or software incidentally and would otherwise create false hits.
IT_KEYWORDS = re.compile(
    r"(?:программист\w*|разработчик\w*|developer|software engineer|"
    r"инженер-программист|backend|back-end|frontend|front-end|"
    r"full[ -]?stack|devops|sre|qa(?: engineer)?|тестировщик\w*|"
    r"data\s*(?:analyst|engineer|scientist)|аналитик\w* данных|"
    r"дата[- ]?аналитик|дата[- ]?сайентист|machine learning|ml engineer|"
    r"машинн\w+ обучен\w*|кибербезопасност\w*|security engineer|"
    r"системн\w+ администратор\w*|сетев\w+ инженер\w*|"
    r"администратор баз данных|database administrator|"
    r"дизайнер интерфейс\w*|ux/ui|ui/ux|ux designer|ui designer|product designer)",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
LOG = logging.getLogger("telegram_collector")


@dataclass(frozen=True)
class RawItem:
    source: str
    external_id: str
    url: str
    fetched_at: str
    published_at: str | None
    payload: dict[str, Any]


def is_it_post(text: str) -> bool:
    """Use the first non-empty line as the post heading for IT classification."""
    title = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return bool(IT_KEYWORDS.search(title))


def _message_links(message: Any) -> list[str]:
    """Collect visible and entity-backed URLs, including Telegram text links."""
    text = message.message or ""
    links = set(URL_RE.findall(text))
    for entity in message.entities or []:
        if isinstance(entity, MessageEntityTextUrl):
            links.add(entity.url)
        elif isinstance(entity, MessageEntityUrl):
            # Telethon handles its UTF-16 entity offsets for us.
            links.update(
                text
                for _, text in message.get_entities_text(MessageEntityUrl)
                if text
            )
    links.discard("")
    return sorted(links)


def _iso_utc(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _as_raw_item(message: Any, fetched_at: str) -> RawItem | None:
    text = (message.message or "").strip()
    if not text or not is_it_post(text):
        return None

    channel_name = getattr(message.chat, "username", None) or CHANNEL
    return RawItem(
        source=f"telegram:{channel_name}",
        external_id=str(message.id),
        url=f"https://t.me/{channel_name}/{message.id}",
        fetched_at=fetched_at,
        published_at=_iso_utc(message.date),
        payload={
            "text": text,
            "links": _message_links(message),
            "views": message.views,
            "forwards": message.forwards,
            "post_author": message.post_author,
            "is_forward": message.forward is not None,
            "is_edited": message.edit_date is not None,
        },
    )


def _load_last_id() -> int:
    if not STATE_FILE.exists():
        return 0
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return int(state.get("last_message_id", 0))
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Cannot read checkpoint {STATE_FILE}: {exc}") from exc


def _save_last_id(message_id: int) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
    temp_file.write_text(json.dumps({"last_message_id": message_id}), encoding="utf-8")
    temp_file.replace(STATE_FILE)


async def collect() -> list[RawItem]:
    """Fetch new channel messages and persist matching posts as JSON Lines."""
    api_id = os.getenv("TELEGRAM_API_ID")
    api_hash = os.getenv("TELEGRAM_API_HASH")
    if not api_id or not api_hash:
        raise RuntimeError("Set TELEGRAM_API_ID and TELEGRAM_API_HASH in the environment.")

    last_id = _load_last_id()
    fetched_at = _iso_utc(datetime.now(timezone.utc)) or ""
    items: list[RawItem] = []
    max_seen_id = last_id

    async with TelegramClient(SESSION, int(api_id), api_hash) as client:
        try:
            # min_id makes the run incremental. Telethon returns newest first;
            # reverse=True gives chronological order, useful for checkpointing.
            async for message in client.iter_messages(
                CHANNEL, min_id=last_id, limit=BATCH_SIZE, reverse=True
            ):
                max_seen_id = max(max_seen_id, message.id)
                item = _as_raw_item(message, fetched_at)
                if item is not None:
                    items.append(item)
        except FloodWaitError as exc:
            LOG.warning("Telegram requested a %s second wait; waiting", exc.seconds)
            await asyncio.sleep(exc.seconds)
            raise

    if max_seen_id > last_id:
        OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with OUTPUT_FILE.open("a", encoding="utf-8") as stream:
            for item in items:
                stream.write(json.dumps(asdict(item), ensure_ascii=False) + "\n")
        _save_last_id(max_seen_id)

    LOG.info("Scanned through message %s; collected %s IT posts", max_seen_id, len(items))
    return items


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        results = asyncio.run(collect())
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
    print(f"Collected {len(results)} matching posts from @{CHANNEL}.")
