import asyncio
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from pydantic import AwareDatetime, Field, TypeAdapter

from btc_os.intel.models import Document, Record
from btc_os.intel.sources import LIMIT, normalize, published_time


class MacroRelease(Record):
    release_id: str = Field(max_length=100)
    series: str = Field(max_length=100)
    source: str = Field(max_length=100)
    scheduled_utc: AwareDatetime
    published_at: AwareDatetime | None = None
    consensus_asof: AwareDatetime | None = None
    actual: float | None = None
    consensus: float | None = None
    previous: float | None = None
    surprise_scale: float | None = Field(default=None, gt=0)
    revision: int = Field(default=0, ge=0)

    def surprise(self, asof: datetime) -> float | None:
        if (
            self.actual is not None
            and self.consensus is not None
            and self.surprise_scale is not None
            and self.consensus_asof is not None
            and self.published_at is not None
            and self.consensus_asof < self.published_at <= asof
        ):
            return (self.actual - self.consensus) / self.surprise_scale
        return None


MACRO = TypeAdapter(list[MacroRelease])


def read_macro(path: Path) -> list[MacroRelease]:
    with path.open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Macro snapshot exceeds limit")
    rows = MACRO.validate_json(data)
    if len(rows) > 200:
        raise ValueError("Too many macro entries in snapshot")
    return rows


async def x_documents(
    client: httpx.AsyncClient, token: str, user_id: str, stamp: datetime
) -> list[Document]:
    async with (
        asyncio.timeout(12),
        client.stream(
            "GET",
            f"https://api.x.com/2/users/{user_id}/tweets",
            headers={"Authorization": f"Bearer {token}"},
            params={"max_results": 5, "tweet.fields": "author_id,created_at,referenced_tweets"},
        ) as response,
    ):
        response.raise_for_status()
        data = bytearray()
        async for part in response.aiter_bytes():
            data.extend(part)
            if len(data) > LIMIT:
                raise ValueError("Social response exceeds limit")
    body = json.loads(bytes(data))
    if not isinstance(body, dict):
        raise ValueError("Unexpected social response")
    return parse_x_rows(body, user_id, stamp)


def parse_x_rows(body: dict[str, Any], user_id: str, stamp: datetime) -> list[Document]:
    items = []
    for row in body.get("data") or []:
        if row.get("author_id") != user_id:
            continue
        post_id = row["id"]
        if not isinstance(post_id, str) or not post_id.isascii() or not post_id.isdecimal():
            continue
        references = [item["type"] for item in row.get("referenced_tweets", [])]
        if "retweeted" in references:
            continue
        published = published_time(row["created_at"], stamp)
        if not published or published > stamp or stamp - published > timedelta(hours=24):
            continue
        excerpt = normalize(row["text"])[:1000]
        if not excerpt:
            continue
        post_kind = (
            "quote" if "quoted" in references else "reply" if "replied_to" in references else "post"
        )
        items.append(
            Document(
                id=hashlib.sha256(f"x:{post_id}".encode()).hexdigest(),
                event_key=f"x:{post_id}",
                source="x",
                url=f"https://x.com/i/web/status/{post_id}",
                title=f"X {post_kind} · account {user_id}",
                excerpt=excerpt,
                published_at=published,
                first_seen_at=stamp,
                verified_source=False,
            )
        )
    return items
