import asyncio
import hashlib
import json
import math
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from pydantic import AwareDatetime, Field, TypeAdapter

from btc_os.intel.models import Document, Record, Signal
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


def macro_signal(rows: list[MacroRelease], stamp: datetime) -> Signal:
    upcoming = [row for row in rows if stamp < row.scheduled_utc <= stamp + timedelta(days=1)]
    published = [
        row
        for row in rows
        if row.published_at and stamp - timedelta(hours=6) <= row.published_at <= stamp
    ]
    latest = max(
        published,
        key=lambda row: (row.published_at or row.scheduled_utc, row.revision),
        default=None,
    )
    horizon = timedelta(hours=6)
    values: dict[str, float | int | str | None] = {
        "next_release": min((row.scheduled_utc for row in upcoming), default=stamp).isoformat()
        if upcoming
        else None,
        "reason": "no recent published release",
    }
    score = None
    if latest:
        surprise = latest.surprise(stamp)
        if surprise is not None and not math.isfinite(surprise):
            surprise = None
        # Restrict the tightening interpretation to explicitly identified inflation
        # and policy-rate series. Employment and growth surprises are contextual.
        signed = latest.series.casefold().strip() in {
            "cpi",
            "pce",
            "core cpi",
            "core pce",
            "fed policy rate",
            "ecb policy rate",
            "boj policy rate",
        }
        revision = latest.revision > 0
        score = (
            -math.tanh(surprise / 2) if surprise is not None and signed and not revision else None
        )
        values |= {
            "source": latest.source,
            "series": latest.series,
            "release_id": latest.release_id,
            "revision": latest.revision,
            "scheduled_utc": latest.scheduled_utc.isoformat(),
            "published_at": latest.published_at.isoformat() if latest.published_at else None,
            "observed_at": stamp.isoformat(),
            "actual": latest.actual,
            "previous": latest.previous,
            "consensus": latest.consensus
            if latest.consensus_asof and latest.consensus_asof <= stamp
            else None,
            "surprise": surprise,
            "reason": "revised release"
            if revision
            else "pre-release consensus or scale missing"
            if surprise is None
            else "inflation or rate surprise"
            if signed
            else "direction ambiguous for release type",
        }
    observed = latest.published_at if latest and latest.published_at else stamp
    return Signal(
        expert="macro",
        asof_utc=stamp,
        expiry_utc=observed + horizon,
        horizon="6h",
        availability="delayed" if latest else "unavailable",
        score=score,
        quality=0.5 if score is not None else 0,
        evidence_count=int(latest is not None),
        values=values,
        supporting_event_ids=[latest.release_id] if latest else [],
    )


def read_macro(path: Path) -> list[MacroRelease]:
    with path.open("rb") as source:
        data = source.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Macro snapshot exceeds limit")
    rows = MACRO.validate_json(data)
    if len(rows) > 200:
        raise ValueError("Too many macro entries in snapshot")
    return rows


def bls_schedule(content: bytes, asof: datetime) -> list[tuple[datetime, str]]:
    data = re.sub(r"\r?\n[ \t]", "", content.decode("utf-8-sig"))
    if "BEGIN:VCALENDAR" not in data or "END:VCALENDAR" not in data:
        raise ValueError("Invalid BLS calendar")
    upcoming = []
    for event in re.findall(r"BEGIN:VEVENT\r?\n(.*?)\r?\nEND:VEVENT", data, re.S):
        release = re.search(
            r"^DTSTART;TZID=(?:US-Eastern|America/New_York):(\d{8}T\d{6})\r?$", event, re.M
        )
        name = re.search(r"^SUMMARY:(.+?)\r?$", event, re.M)
        if release and name:
            stamp = (
                datetime.strptime(release.group(1), "%Y%m%dT%H%M%S")
                .replace(tzinfo=ZoneInfo("America/New_York"))
                .astimezone(UTC)
            )
            if asof <= stamp <= asof + timedelta(days=7):
                upcoming.append((stamp, normalize(name.group(1))[:160]))
    return sorted(set(upcoming))


async def fred_release_dates(client: httpx.AsyncClient, key: str, day: date) -> dict[str, str]:
    """Dates only. The FRED calendar is neither a time of release nor a forecast."""
    dates = {}
    for rid, label in ((10, "CPI"), (50, "Employment Situation")):
        try:
            response = await client.get(
                "https://api.stlouisfed.org/fred/release/dates",
                params={
                    "api_key": key,
                    "file_type": "json",
                    "release_id": rid,
                    "realtime_start": day.isoformat(),
                    "realtime_end": (day + timedelta(days=45)).isoformat(),
                    "include_release_dates_with_no_data": "true",
                    "sort_order": "asc",
                    "limit": 5,
                },
                timeout=10,
            )
            response.raise_for_status()
            found = [
                date.fromisoformat(r["date"])
                for r in response.json()["release_dates"]
                if int(r["release_id"]) == rid
            ]
            valid = [d for d in found if day <= d <= day + timedelta(days=45)]
            if valid:
                dates[f"{label} calendar date (FRED)"] = min(valid).isoformat()
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return dates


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
