import asyncio
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.exc import SQLAlchemyError

from btc_os.domain import now

HistoryQuery = Callable[[str, str, datetime, datetime], list[dict[str, str]]]
WINDOW = timedelta(minutes=61)
REFRESH = timedelta(seconds=45)
BUCKET_SECONDS = 15


class ChartHistory:
    """One bounded chart cache, independent from execution and account equity."""

    def __init__(self, query: HistoryQuery):
        self.query = query
        self.lock = asyncio.Lock()
        self.key: tuple[str, str] | None = None
        self.points: list[dict[str, str]] = []
        self.end: datetime | None = None
        self.last_attempt: datetime | None = None
        self.status = "waiting"

    async def read(self, instrument: str, source: str) -> dict[str, Any]:
        async with self.lock:
            stamp = now()
            end = stamp.replace(
                second=stamp.second // BUCKET_SECONDS * BUCKET_SECONDS, microsecond=0
            )
            if self.key != (instrument, source):
                self.key = (instrument, source)
                self.end = self.last_attempt = None
                self.points = []
            if not self.last_attempt or stamp - self.last_attempt >= REFRESH:
                self.last_attempt = stamp
                start = (
                    max(end - WINDOW, self.end - timedelta(minutes=1)) if self.end else end - WINDOW
                )
                try:
                    newer = await asyncio.to_thread(self.query, instrument, source, start, end)
                except SQLAlchemyError:
                    self.status = "unavailable"
                else:
                    # Re-read a short overlap to include quotes ingested just after a boundary.
                    self.points = [
                        point
                        for point in self.points
                        if end - WINDOW <= datetime.fromisoformat(point["timestamp"]) < start
                    ] + newer
                    self.end = end
                    self.status = "ready"
            return {
                "instrument": instrument,
                "source": source,
                "status": self.status,
                "points": self.points,
            }
