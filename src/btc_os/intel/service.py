import asyncio
import math
import uuid
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from statistics import StatisticsError, correlation, median, stdev
from time import perf_counter
from typing import Any
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

import httpx
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from btc_os.config import Settings
from btc_os.domain import Quote, now
from btc_os.engine import ReferenceStrategy
from btc_os.intel.context import (
    EXPERTS,
    FRED_SERIES,
    cross_asset_pressure,
    derivatives_pressure,
    directional_scores,
    finite,
    order_flow,
    sessions,
)
from btc_os.intel.models import Event, Expert, Signal, news_event_key
from btc_os.intel.optional import (
    bls_schedule,
    fred_release_dates,
    macro_signal,
    read_macro,
    x_documents,
)
from btc_os.intel.profile import MarketProfile, historical_slots
from btc_os.intel.research import Outcome, calibration_report, residual_move_bps
from btc_os.intel.sources import (
    MODEL,
    OLLAMA_URL,
    PRESS_NEWS_HOSTS,
    PROMPT_ID,
    RSS_FEEDS,
    Feed,
    HealthTracker,
    InvalidExtraction,
    canonical_link,
    coverage_match,
    directional_exclusion,
    extract,
    parse_feed,
    retrieve,
)
from btc_os.intel.store import IntelStore
from btc_os.intel.timing import assess

MarketState = tuple[Quote | None, float, float, int]
PRESS_NEWS_WEIGHT = 0.5


def _distinct_press_events(press: Sequence[Event], primary: dict[str, Event]) -> list[Event]:
    originals = [event.document for event in primary.values()]
    distinct: dict[tuple[str, str], Event | None] = {}
    for event in press:
        doc = event.document
        text_key = (doc.title.casefold(), doc.excerpt.casefold())
        if doc.primary_reference and not doc.ambiguous_reference:
            original = primary.get(news_event_key(doc.primary_reference))
            if (
                original
                and (published := original.document.published_at) is not None
                and doc.published_at is not None
                and published <= doc.published_at
            ):
                distinct[text_key] = None
                continue
        elif coverage_match(doc, originals) is not None:
            distinct[text_key] = None
            continue
        distinct.setdefault(text_key, event)
    return [event for event in distinct.values() if event is not None]


@dataclass
class SourceState:
    etag: str | None = None
    failures: int = 0


class Intelligence:
    def __init__(
        self,
        config: Settings,
        market: Callable[[], MarketState],
        public: Callable[[httpx.AsyncClient, str, dict[str, str]], Awaitable[list[dict[str, Any]]]],
    ):
        self.config = config
        self.market = market
        self.public = public
        self.store = IntelStore(config.database_url.get_secret_value())
        self.profile = MarketProfile(self.store.profile_samples)
        self.health = HealthTracker()
        self.wake = asyncio.Event()
        self.context: dict[Expert, Signal] = {}
        self.snapshot: dict[str, Any] = {"mode": "shadow", "status": "starting"}
        self.macro_context: Signal | None = None
        self.bls_context: dict[str, float | int | str | None] = {}
        self.last_eth_btc: tuple[datetime, float] | None = None
        self.last_eth_usdc: tuple[datetime, str, float, float] | None = None
        self.eth_btc_returns: deque[tuple[float, float]] = deque(maxlen=30)
        self.previous_derivatives: tuple[datetime, str, float, float] | None = None
        self.advanced_market: dict[str, float] = {}
        self.previous_flow: tuple[str, float, float, int] | None = None
        self.flow_samples: deque[float] = deque(maxlen=60)
        self.flow_profile: tuple[tuple[str, datetime], list[float]] | None = None
        self.local_strategy = ReferenceStrategy()
        self.last_quote: datetime | None = None
        self.strategy_instrument: str | None = None
        self.model_identity = MODEL
        self.model_checked_at: datetime | None = None
        self.calibration: dict[str, Any] = {"status": "insufficient_observations", "n": 0}
        self.news_validation: dict[str, Any] = {"status": "insufficient_observations", "n": 0}
        self.calibration_instrument: str | None = None
        self.calibration_checked_at: datetime | None = None
        self.last_extraction_ms: float | None = None
        self.queue_sample = 0
        self.extractions = {"valid": 0, "quarantined": 0, "transport_errors": 0}
        self.database_bytes: int | None = None

    async def report(self, name: str, ok: bool, detail: str) -> None:
        record = self.health.record(name, ok, detail)
        with suppress(SQLAlchemyError):
            await asyncio.to_thread(self.store.health, record)

    async def collector(self, client: httpx.AsyncClient, feed: Feed) -> None:
        state = SourceState()
        while True:
            error = None
            try:
                content, tag = await retrieve(
                    client,
                    feed.url,
                    {"If-None-Match": state.etag} if state.etag else None,
                    max_bytes=feed.max_bytes,
                    timeout_seconds=feed.timeout_seconds,
                )
                if content is not None:
                    items = parse_feed(content, feed, now())
                    await asyncio.to_thread(self.store.add_documents, items)
                    self.wake.set()
                    state.etag = tag
            except httpx.HTTPStatusError as exc:
                error = f"http_{exc.response.status_code}"
            except (httpx.TimeoutException, TimeoutError):
                error = "feed_timeout"
            except httpx.HTTPError:
                error = "feed_fetch_failed"
            except (ValueError, ParseError):
                error = "feed_format_invalid"
            except SQLAlchemyError:
                error = "feed_storage_failed"
            else:
                state.failures = 0
                await self.report(feed.name, True, "not_modified" if content is None else "rss")
            if error is not None:
                state.failures += 1
                await self.report(feed.name, False, error)
                if feed.name == "bls" and (state.failures == 1 or state.failures % 6 == 0):
                    await self.bls_alternatives(client)
            await asyncio.sleep(
                self.config.intel_news_poll_seconds * min(8, 2 ** min(state.failures, 3))
            )

    async def bls_alternatives(self, client: httpx.AsyncClient) -> None:
        # Keep the failing aggregate visible. Only official individual releases.
        for code in ("cpi", "empsit"):
            feed = Feed("bls_" + code, f"https://www.bls.gov/feed/{code}.rss", ("www.bls.gov",))
            try:
                content, _ = await retrieve(client, feed.url)
                docs = parse_feed(content or b"", feed, now())
                if docs:
                    await asyncio.to_thread(self.store.add_documents, docs)
                    self.wake.set()
            except httpx.HTTPStatusError as exc:
                await self.report(feed.name, False, f"http_{exc.response.status_code}")
            except (httpx.HTTPError, TimeoutError, ValueError, ParseError, SQLAlchemyError):
                await self.report(feed.name, False, "release_feed_unavailable")
            else:
                await self.report(feed.name, True, f"official fallback · {len(docs)} recent items")

    async def bls_observations(self, client: httpx.AsyncClient) -> None:
        # Official unregistered API. Observation periods do not identify release
        # timestamps or pre-release consensus, so these rows are contextual.
        import json

        while True:
            stamp = now()
            values: dict[str, float | int | str | None] = {"source": "BLS Public Data API"}
            for label, series in (("CPI-U", "CUUR0000SA0"), ("Nonfarm payrolls", "CES0000000001")):
                try:
                    body, _ = await retrieve(
                        client, f"https://api.bls.gov/publicAPI/v1/timeseries/data/{series}"
                    )
                    payload = json.loads(body or b"null")
                    if (
                        not isinstance(payload, dict)
                        or payload.get("status") != "REQUEST_SUCCEEDED"
                    ):
                        continue
                    rows = payload["Results"]["series"]
                    if len(rows) != 1 or rows[0]["seriesID"] != series:
                        continue
                    latest = next(row for row in rows[0]["data"] if row["period"] != "M13")
                    values[label] = finite(latest["value"])
                    values[label + " observation"] = latest["year"] + "-" + latest["period"][1:]
                except (
                    httpx.HTTPError,
                    TimeoutError,
                    ValueError,
                    TypeError,
                    KeyError,
                    StopIteration,
                ):
                    continue
            found = (len(values) - 1) // 2
            await self.report("bls_api", found > 0, f"{found}/2 official observations")
            try:
                body, _ = await retrieve(
                    client, "https://www.bls.gov/schedule/news_release/bls.ics"
                )
                calendar = bls_schedule(body or b"", stamp)
                if calendar:
                    values["next BLS release UTC"] = calendar[0][0].isoformat()
                    values["next BLS release"] = calendar[0][1]
                await self.report("bls_calendar", True, f"{len(calendar)} next-week releases")
            except httpx.HTTPStatusError as exc:
                await self.report("bls_calendar", False, f"http_{exc.response.status_code}")
            except (httpx.HTTPError, TimeoutError, ValueError):
                await self.report("bls_calendar", False, "calendar_unavailable")
            if "next BLS release UTC" not in values and self.config.intel_fred_key:
                dates = await fred_release_dates(
                    client,
                    self.config.intel_fred_key.get_secret_value(),
                    stamp.astimezone(ZoneInfo("America/New_York")).date(),
                )
                values.update(dates)
                await self.report(
                    "fred_calendar", bool(dates), f"{len(dates)}/2 release dates only"
                )
            if found:
                values["official series count"] = found
            self.bls_context = values if len(values) > 1 else {}
            await asyncio.sleep(6 * 3600 - max(0, (now() - stamp).total_seconds()))

    async def extraction_loop(self, client: httpx.AsyncClient) -> None:
        if not self.config.intel_ollama_enabled:
            return
        while True:
            self.wake.clear()
            delay = 30
            try:
                items = await asyncio.to_thread(self.store.pending, now() - timedelta(hours=24), 8)
                self.queue_sample = len(items)
                for doc in items:
                    stamp = now()
                    try:
                        if not self.model_checked_at or stamp - self.model_checked_at >= timedelta(
                            minutes=5
                        ):
                            reply = await client.get(OLLAMA_URL + "/api/tags", timeout=5)
                            reply.raise_for_status()
                            info = next(
                                (row for row in reply.json()["models"] if row["name"] == MODEL),
                                None,
                            )
                            if not info or not info.get("digest"):
                                await self.report("ollama", False, "configured_model_not_found")
                                delay = 90
                                break
                            self.model_identity = f"{MODEL}@{info['digest']}"
                            self.model_checked_at = stamp
                        request_start = perf_counter()
                        item, _ = await extract(
                            client,
                            doc.title,
                            doc.excerpt,
                            cpu_only=self.config.intel_ollama_cpu_only,
                        )
                        self.last_extraction_ms = round((perf_counter() - request_start) * 1000, 1)
                    except httpx.HTTPStatusError as exc:
                        # Provider errors leave documents durable and pending for retry.
                        self.extractions["transport_errors"] += 1
                        await self.report("ollama", False, f"http_{exc.response.status_code}")
                        delay = 90
                        break
                    except (httpx.HTTPError, TimeoutError):
                        self.extractions["transport_errors"] += 1
                        await self.report("ollama", False, "offline_or_timeout")
                        delay = 90
                        break
                    except (
                        ValidationError,
                        ValueError,
                        KeyError,
                        TypeError,
                        AttributeError,
                    ) as invalid:
                        category = (
                            invalid.category
                            if isinstance(invalid, InvalidExtraction)
                            else "schema_or_json"
                        )
                        self.extractions["quarantined"] += 1
                        await self.report("ollama", False, category)
                        event = Event(
                            id=doc.id,
                            document=doc,
                            processed_at=now(),
                            expires_at=stamp,
                            model_version=f"{self.model_identity}/prompt-{PROMPT_ID}",
                            status="quarantine",
                            reason=category,
                        )
                    else:
                        event = Event(
                            id=doc.id,
                            document=doc,
                            processed_at=now(),
                            expires_at=(doc.published_at or doc.first_seen_at)
                            + timedelta(hours=24),
                            model_version=f"{self.model_identity}/prompt-{PROMPT_ID}",
                            status="valid",
                            extraction=item,
                        )
                        self.extractions["valid"] += 1
                        await self.report("ollama", True, "validated_local_extraction")
                    await asyncio.to_thread(self.store.event, event)
            except SQLAlchemyError:
                await self.report("ollama", False, "intelligence_storage_unavailable")
                delay = 90
            # A bounded batch and single worker cap CPU/VRAM usage even during catch-up.
            if delay > 30:
                await asyncio.sleep(delay)
            else:
                with suppress(TimeoutError):
                    await asyncio.wait_for(self.wake.wait(), timeout=delay)

    @property
    def social_enabled(self) -> bool:
        settings = self.config
        return bool(
            settings.intel_x_budget_accepted
            and settings.intel_x_token
            and settings.intel_x_accounts
            and settings.intel_x_monthly_requests
        )

    async def optional_social(self, client: httpx.AsyncClient) -> None:
        token = self.config.intel_x_token
        if not token or not self.social_enabled:
            return
        delay = 3600
        while True:
            try:
                for account in self.config.intel_x_accounts:
                    stamp = now()
                    if not await asyncio.to_thread(
                        self.store.reserve_social_call, stamp, self.config.intel_x_monthly_requests
                    ):
                        await self.report("x", True, "monthly_request_cap_reached")
                        break
                    posts = await x_documents(client, token.get_secret_value(), account, stamp)
                    await asyncio.to_thread(self.store.add_documents, posts)
                    self.wake.set()
                    await self.report("x", True, "allowlisted_account_timeline")
                    await asyncio.sleep(1)
                delay = 3600
            except (
                httpx.HTTPError,
                TimeoutError,
                ValueError,
                KeyError,
                TypeError,
                SQLAlchemyError,
            ):
                await self.report("x", False, "fetch_parse_or_store_failed")
                delay = min(delay * 2, 8 * 3600)
            await asyncio.sleep(delay)

    async def optional_macro(self) -> None:
        if not self.config.intel_macro_path:
            return
        while True:
            stamp = now()
            try:
                rows = await asyncio.to_thread(read_macro, self.config.intel_macro_path)
                self.macro_context = macro_signal(rows, stamp)
                await self.report("structured_macro", True, "configured_snapshot")
            except (OSError, ValueError, ValidationError):
                self.macro_context = None
                await self.report("structured_macro", False, "invalid_or_missing_snapshot")
            await asyncio.sleep(120)

    async def optional_fred(self, client: httpx.AsyncClient) -> None:
        if not self.config.intel_fred_key:
            return
        while True:
            stamp = now()
            local = stamp.astimezone(ZoneInfo("America/New_York"))
            vintage = local.date() - timedelta(days=1)
            values: dict[str, float | int | str | None] = {}
            series: dict[str, list[tuple[date, float]]] = {}
            failures = 0
            failed_series = []
            for key, name in FRED_SERIES.items():
                try:
                    response = await client.get(
                        "https://api.stlouisfed.org/fred/series/observations",
                        params={
                            "api_key": self.config.intel_fred_key.get_secret_value(),
                            "series_id": key,
                            "file_type": "json",
                            "sort_order": "desc",
                            "limit": 60,
                            "realtime_start": vintage.isoformat(),
                            "realtime_end": vintage.isoformat(),
                        },
                        timeout=10,
                    )
                    response.raise_for_status()
                    rows = sorted(
                        (date.fromisoformat(r["date"]), finite(r["value"]))
                        for r in response.json()["observations"]
                        if r["value"] != "."
                    )
                    latest_date, latest = rows[-1]
                    if not timedelta(0) <= vintage - latest_date <= timedelta(days=7):
                        raise ValueError("Stale daily series")
                    series[name] = rows
                    values[name] = latest
                    values[name + " date"] = latest_date.isoformat()
                    if len(rows) >= 2:
                        values[name + " change"] = round(latest - rows[-2][1], 6)
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
                    failures += 1
                    category = (
                        f"HTTP {exc.response.status_code}"
                        if isinstance(exc, httpx.HTTPStatusError)
                        else "stale or unavailable"
                    )
                    failed_series.append(f"{key} ({category})")
                await asyncio.sleep(0.5)
            quote, _, _, _ = self.market()
            btc: dict[date, float] = {}
            if quote and quote.source == "OKX_EEA_PUBLIC" and series:
                dates = sorted({day for rows in series.values() for day, _ in rows})
                ends = {
                    datetime.combine(day + timedelta(days=1), time(), local.tzinfo): day
                    for day in dates
                }
                with suppress(SQLAlchemyError):
                    closes = await asyncio.to_thread(
                        self.store.profile_samples,
                        quote,
                        [end - timedelta(minutes=1) for end in ends],
                        1,
                        stamp,
                    )
                    btc = {
                        ends[row.timestamp]: row.price for row in closes if row.timestamp in ends
                    }
            score, quality, evidence = cross_asset_pressure(series, btc)
            self.context["cross_asset"] = Signal(
                expert="cross_asset",
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(hours=6),
                horizon="daily",
                availability=("market_closed" if local.weekday() >= 5 else "delayed")
                if values
                else "unavailable",
                evidence_count=len(FRED_SERIES) - failures,
                score=score,
                quality=quality,
                values=values
                | evidence
                | {
                    "missing series": ", ".join(failed_series) or "none",
                    "BTC daily closes": len(btc),
                    "required paired returns": 21,
                    "vintage": vintage.isoformat(),
                    "source": "FRED",
                    "availability_basis": "observation date; daily series",
                },
            )
            await self.report("fred", bool(values), f"{failures} missing series")
            await asyncio.sleep(4 * 3600 if values else 900)

    async def optional_market(self, client: httpx.AsyncClient) -> None:
        if self.config.feed_mode != "okx":
            return
        while True:
            quote, _, _, _ = self.market()
            if quote and quote.source == "OKX_EEA_PUBLIC":
                await asyncio.gather(
                    self.derivatives(client, quote),
                    self.breadth(client, quote),
                    self.depth(client, quote),
                )
            await asyncio.sleep(60)

    async def depth(self, client: httpx.AsyncClient, quote: Quote) -> None:
        stamp = now()
        try:
            row = (
                await self.public(
                    client, "/api/v5/market/books", {"instId": quote.inst_id, "sz": "5"}
                )
            )[0]
            if abs(stamp.timestamp() - int(row["ts"]) / 1000) > 30:
                raise ValueError("Stale depth")
            bids = sum(finite(level[1]) for level in row["bids"][:5])
            asks = sum(finite(level[1]) for level in row["asks"][:5])
            if not bids or not asks or bids < 0 or asks < 0:
                raise ValueError("Incomplete depth")
            self.advanced_market = {
                "depth_top5_bid_contracts": bids,
                "depth_top5_ask_contracts": asks,
                "depth_top5_imbalance": (bids - asks) / (bids + asks),
                "depth_observed_unix": stamp.timestamp(),
            }
            await self.report("okx_depth", True, "sampled_top_five")
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            self.advanced_market = {}
            await self.report("okx_depth", False, "depth_missing_or_stale")

    async def derivatives(self, client: httpx.AsyncClient, quote: Quote) -> None:
        stamp = now()
        values: dict[str, float | int | str | None] = {
            "instrument": quote.inst_id,
            "source": quote.source,
        }
        for path, field, label in (
            ("/api/v5/public/open-interest", "oi", "open_interest_contracts"),
            ("/api/v5/public/funding-rate", "fundingRate", "indicative_funding_rate"),
            ("/api/v5/public/mark-price", "markPx", "mark_price"),
        ):
            try:
                params = {"instId": quote.inst_id}
                if field in {"oi", "markPx"}:
                    params["instType"] = "FUTURES"
                result = await self.public(client, path, params)
                row = result[0]
                if (
                    row["instId"] != quote.inst_id
                    or abs(stamp.timestamp() - int(row["ts"]) / 1000) > 90
                ):
                    continue
                values[label] = finite(row[field])
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                continue
        count = len(values) - 2
        mark = values.get("mark_price")
        if (
            isinstance(mark, float)
            and mark > 0
            and abs((stamp - quote.timestamp).total_seconds()) < 10
        ):
            values["last_mark_diff_bps"] = (float(quote.last) / mark - 1) * 10000
        values["spot_basis"] = (
            None  # The exact USD spot ticker is unavailable in tested EEA discovery.
        )
        contracts = values.get("open_interest_contracts")
        observed_oi = contracts if isinstance(contracts, float) and contracts > 0 else None
        score, evidence = derivatives_pressure(self.previous_derivatives, stamp, quote, observed_oi)
        if observed_oi is not None and 0 <= (stamp - quote.timestamp).total_seconds() <= 10:
            self.previous_derivatives = (stamp, quote.inst_id, observed_oi, float(quote.last))
        # The mark differential is not a spot basis. Indicative funding is contextual.
        self.context["derivatives"] = Signal(
            expert="derivatives",
            asof_utc=stamp,
            expiry_utc=stamp + timedelta(minutes=3),
            horizon="1m",
            availability="real_time" if count else "unavailable",
            evidence_count=count,
            score=score,
            quality=0.5 if score is not None else 0,
            values=values | evidence,
        )
        await self.report("okx_derivatives", count > 0, f"{count}/3 fields present")

    async def breadth(self, client: httpx.AsyncClient, quote: Quote) -> None:
        stamp = now()
        values: dict[str, float | int | str | None] = {}
        for inst in ("ETH-BTC", "ETH-USDC", "USDC-USDT"):
            try:
                row = (await self.public(client, "/api/v5/market/ticker", {"instId": inst}))[0]
                if row["instId"] != inst or abs(stamp.timestamp() - int(row["ts"]) / 1000) > 60:
                    continue
                price = finite(row["last"])
                if price > 0:
                    values[inst] = price
            except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                continue
        eth_btc = values.get("ETH-BTC")
        score = None
        if isinstance(eth_btc, float):
            previous = self.last_eth_btc
            self.last_eth_btc = (stamp, eth_btc)
            if previous and stamp - previous[0] <= timedelta(minutes=3):
                change = math.log(eth_btc / previous[1]) * 10000
                values["eth_btc_change_bps"] = change
                score = math.tanh(change / 25) if change else None
        stable = values.get("USDC-USDT")
        if isinstance(stable, float):
            values["stablecoin_relative_deviation_bps"] = (stable - 1) * 10000
        eth_usdc = values.get("ETH-USDC")
        observed = len(values.keys() & {"ETH-BTC", "ETH-USDC", "USDC-USDT"})
        if isinstance(eth_usdc, float) and 0 <= (stamp - quote.timestamp).total_seconds() <= 10:
            prior = self.last_eth_usdc
            self.last_eth_usdc = (stamp, quote.inst_id, eth_usdc, float(quote.last))
            if (
                prior
                and prior[1] == quote.inst_id
                and timedelta(0) < stamp - prior[0] <= timedelta(minutes=3)
            ):
                self.eth_btc_returns.append(
                    (math.log(eth_usdc / prior[2]), math.log(float(quote.last) / prior[3]))
                )
            else:
                self.eth_btc_returns.clear()
            if len(self.eth_btc_returns) >= 20:
                eth, btc = zip(*self.eth_btc_returns, strict=True)
                values["eth_usdc_return_volatility_bps"] = stdev(eth) * 10_000
                with suppress(StatisticsError):
                    values["eth_usdc_btc_usd_return_correlation"] = correlation(eth, btc)
        self.context["crypto_breadth"] = Signal(
            expert="crypto_breadth",
            asof_utc=stamp,
            expiry_utc=stamp + timedelta(minutes=3),
            horizon="1m",
            availability="real_time" if values else "unavailable",
            evidence_count=len(values),
            score=score,
            quality=0.5 if score is not None else 0,
            values=values
            | {
                "source": "OKX_EEA_PUBLIC",
                "reason": "ETH/BTC relative momentum"
                if score is not None
                else "no fresh relative move",
            },
        )
        await self.report("okx_breadth", observed > 0, f"{observed}/3 instruments present")

    def pre_event_returns(
        self, quote: Quote, event_time: datetime, stamp: datetime
    ) -> Sequence[float]:
        end = event_time.replace(second=0, microsecond=0)
        prices = self.store.minute_closes(quote, end, stamp)
        return [
            math.log(b / a) * 10_000
            for (start, a), (finish, b) in zip(prices, prices[1:], strict=False)
            if finish - start == timedelta(minutes=1)
        ]

    def reference_target(self, quote: Quote | None, stamp: datetime) -> float:
        if not quote or not 0 <= (stamp - quote.timestamp).total_seconds() <= 10:
            self.local_strategy.prices.clear()
            self.last_quote = None
            return 0
        if self.strategy_instrument != quote.inst_id or (
            self.last_quote and quote.timestamp - self.last_quote > timedelta(seconds=90)
        ):
            self.local_strategy.prices.clear()
        self.strategy_instrument = quote.inst_id
        self.last_quote = quote.timestamp
        return float(self.local_strategy.target(quote.last))

    def reference_entry_cap(self, quote: Quote, requested: Decimal) -> Decimal:
        snapshot = self.snapshot
        if snapshot.get("status") != "ready":
            return Decimal(0)
        shadow = snapshot["shadow"]
        stamp = datetime.fromisoformat(shadow["asof_utc"])
        if (
            shadow["instrument"] != quote.inst_id
            or not timedelta(0) <= now() - stamp <= timedelta(seconds=90)
            or Decimal(str(shadow["raw_target"])) * requested <= 0
        ):
            return Decimal(0)
        return Decimal(str(shadow["suggested_target"]))

    def news_signals(
        self,
        events: list[Event],
        stamp: datetime,
        quote: Quote | None,
        review: dict[str, str] | None = None,
    ) -> tuple[list[Signal], list[Event]]:
        valid = [
            event
            for event in events
            if event.status == "valid"
            and event.processed_at <= stamp < event.expires_at
            and event.document.published_at is not None
            and event.document.published_at <= event.document.first_seen_at <= event.processed_at
        ]
        primary_by_claim: dict[str, Event] = {}
        press_by_claim: dict[str, Event] = {}
        relevant_uncertain = 0
        excluded: dict[str, int] = {}

        def skip(item: Event, reason: str) -> None:
            excluded[reason] = excluded.get(reason, 0) + 1
            if review is not None:
                review[item.id] = reason

        valid_ids = {item.id for item in valid}
        for item in events:
            if item.id not in valid_ids:
                skip(item, "quarantine" if item.status != "valid" else "timing or expired")
        for event in sorted(valid, key=lambda event: (event.processed_at, event.id)):
            extraction = event.extraction
            doc = event.document
            if not extraction or doc.novelty != "original":
                skip(event, "missing extraction or repost")
                continue
            if extraction.event_type == "macro" or extraction.asset_scope == "unrelated":
                skip(event, "macro" if extraction.event_type == "macro" else "unrelated")
                continue
            if min(extraction.relevance, extraction.extraction_reliability) < 0.5:
                skip(event, "low relevance or reliability")
                continue
            if not doc.verified_source and not canonical_link(
                doc.url, PRESS_NEWS_HOSTS.get(doc.source, ())
            ):
                skip(event, "source outside allowlist")
                continue
            if extraction.directional_implication not in {"bullish", "bearish"}:
                skip(event, "direction withheld")
                relevant_uncertain += 1
                continue
            if reason := directional_exclusion(extraction, doc.title, doc.excerpt):
                skip(event, reason)
                relevant_uncertain += 1
                continue
            by_claim = primary_by_claim if doc.verified_source else press_by_claim
            by_claim.setdefault(doc.event_key, event)
        primary = list(primary_by_claim.values())
        press = _distinct_press_events(list(press_by_claim.values()), primary_by_claim)
        news = sorted([*primary, *press], key=lambda event: (event.processed_at, event.id))
        if review is not None:
            for item in valid:
                review.setdefault(item.id, "duplicate or linked coverage")
            for item in news:
                review[item.id] = (
                    "included · primary"
                    if item.document.verified_source
                    else "included · press at reduced weight"
                )
        latest = news[-1] if news else None
        signed = []
        reliabilities = []
        for event in news:
            if extraction := event.extraction:
                direction = 1 if extraction.directional_implication == "bullish" else -1
                weight = 1.0 if event.document.verified_source else PRESS_NEWS_WEIGHT
                signed.append(direction * extraction.relevance * weight)
                reliabilities.append(extraction.extraction_reliability * weight)
        net = math.fsum(signed) / len(signed) if signed else 0.0
        score = net if abs(net) > 1e-9 else None
        quality = math.fsum(reliabilities) / (2 * len(reliabilities)) if score is not None else 0.0
        move = self._news_move_bps(latest, stamp, quote)
        confirmed: list[Event] = []
        if primary and quote and (extraction := primary[-1].extraction):
            latest_primary = primary[-1]
            primary_move = (
                move
                if latest is latest_primary
                else self._news_move_bps(latest_primary, stamp, quote)
            )
            if primary_move is not None:
                spread = float(20_000 * (quote.ask - quote.bid) / (quote.ask + quote.bid))
                threshold = spread + 2 * (
                    float(self.config.taker_fee) * 10_000 + float(self.config.slippage_bps)
                )
                direction = 1 if extraction.directional_implication == "bullish" else -1
                if direction * primary_move > threshold:
                    confirmed.append(latest_primary)
        macro = [
            event
            for event in valid
            if event.document.verified_source
            and event.extraction
            and event.extraction.event_type == "macro"
        ]
        return [
            Signal(
                expert="macro",
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(minutes=5),
                horizon="release",
                availability="delayed" if macro or self.bls_context else "unavailable",
                evidence_count=len(macro) + int(self.bls_context.get("official series count") or 0),
                supporting_event_ids=[e.id for e in macro[:10]],
                values={
                    "consensus": None,
                    "surprise": None,
                    "source": "official RSS",
                    "reason": "official data only · pre-release consensus unavailable"
                    if self.bls_context or macro
                    else "no official data",
                    "structured input": "configured" if self.config.intel_macro_path else "off",
                    **self.bls_context,
                },
            ),
            Signal(
                expert="news",
                asof_utc=latest.processed_at if latest else stamp,
                expiry_utc=min(event.expires_at for event in news)
                if news
                else stamp + timedelta(minutes=5),
                horizon="event",
                model_version="r3-expected-news-3",
                availability="delayed" if news or relevant_uncertain else "unavailable",
                score=score,
                quality=quality,
                evidence_count=len(news),
                supporting_event_ids=[event.id for event in news],
                values={
                    "source": latest.document.source if latest else None,
                    "candidate_count": len(events),
                    **{f"excluded · {k}": v for k, v in excluded.items()},
                    "duplicates_or_linked": len(events) - sum(excluded.values()) - len(news),
                    "primary_claims": len(primary),
                    "press_claims": len(press),
                    "observed_move_bps": move,
                    "observed_move_event_id": latest.id if latest else None,
                    "expected_direction": "bullish"
                    if net > 1e-9
                    else "bearish"
                    if net < -1e-9
                    else "uncertain",
                    "reason": "expected impact of eligible claims"
                    if score is not None
                    else "opposing directional claims offset"
                    if news
                    else "relevant claims without a directional judgment"
                    if relevant_uncertain
                    else "no eligible news claim",
                },
            ),
        ], confirmed

    def _news_move_bps(
        self, event: Event | None, stamp: datetime, quote: Quote | None
    ) -> float | None:
        if (
            event
            and (published := event.document.published_at) is not None
            and quote
            and quote.source == "OKX_EEA_PUBLIC"
            and published <= quote.timestamp
            and 0 <= (stamp - quote.timestamp).total_seconds() <= 10
        ):
            with suppress(SQLAlchemyError):
                if release := self.store.reference(quote, published, stamp):
                    return float((quote.last / release.last - 1) * 10_000)
        return None

    def news_forward_results(self, quote: Quote, stamp: datetime) -> dict[str, Any]:
        horizon = timedelta(minutes=30)
        for key, row in self.store.pending_news_predictions(quote.inst_id, stamp, horizon):
            end = datetime.fromisoformat(row["asof_utc"]) + horizon
            exit_ = self.store.reference(quote, end, end)
            if not exit_ or end - exit_.timestamp > timedelta(seconds=60):
                continue
            entry = Quote.model_validate(row["quote"])
            movement = residual_move_bps(entry, exit_, row["direction"], row["friction_bps"])
            self.store.save(
                "score_events",
                "news-outcome:" + key,
                end,
                {
                    "instrument": quote.inst_id,
                    "event_id": row["event_id"],
                    "prediction_at": row["asof_utc"],
                    "outcome_known_at": end.isoformat(),
                    "residual_bps": movement,
                },
            )
        outcomes = self.store.news_prediction_results(quote.inst_id)
        return {
            "status": "observed" if outcomes else "insufficient_observations",
            "n": len(outcomes),
            "positive_after_costs": sum(item > 0 for item in outcomes),
            "horizon_minutes": 30,
        }

    def evaluate_outcomes(self, quote: Quote, stamp: datetime) -> dict[str, Any]:
        horizon = timedelta(minutes=30)
        for row in self.store.pending_outcomes(quote.inst_id, stamp, horizon):
            decision = datetime.fromisoformat(row["asof_utc"])
            end = decision + horizon
            entry = Quote.model_validate(row["decision_quote"])
            exit_ = self.store.reference(quote, end, end)
            if not exit_ or end - exit_.timestamp > timedelta(seconds=60):
                continue
            event = row["shadow"]["event"]
            movement = residual_move_bps(entry, exit_, event["direction"], row["friction_bps"])
            self.store.save(
                "score_events",
                "priced-in:" + event["event_key"],
                end,
                {
                    "timestamp": decision.isoformat(),
                    "outcome_known_at": end.isoformat(),
                    "score": event["priced_in_score"],
                    "priced_in": movement <= 0,
                    "residual_bps": movement,
                    "instrument": quote.inst_id,
                    "horizon_minutes": 30,
                },
            )
        outcomes = [
            Outcome(
                datetime.fromisoformat(row["timestamp"]),
                datetime.fromisoformat(row["outcome_known_at"]),
                row["score"],
                row["priced_in"],
            )
            for row in self.store.calibration_outcomes(quote.inst_id)
        ]
        return calibration_report(outcomes)

    async def score_once(self) -> None:
        stamp = now()
        quote, buy, sell, count = self.market()
        raw_target = self.reference_target(quote, stamp)
        (doc_rows, stories), events = await asyncio.gather(
            asyncio.to_thread(self.store.news_timeline, stamp, 15),
            asyncio.to_thread(self.store.recent_news_events, stamp, 60),
        )
        review: dict[str, str] = {}
        news_signals, confirmed = await asyncio.to_thread(
            self.news_signals, events, stamp, quote, review
        )
        if (
            quote
            and quote.source == "OKX_EEA_PUBLIC"
            and 0 <= (stamp - quote.timestamp).total_seconds() <= 10
        ):
            candidate_ids = set(news_signals[1].supporting_event_ids)
            predictions = []
            for event in events:
                if event.id in candidate_ids and (extraction := event.extraction):
                    predictions.append(
                        {
                            "event_id": event.id,
                            "processed_at": event.processed_at.isoformat(),
                            "asof_utc": stamp.isoformat(),
                            "instrument": quote.inst_id,
                            "direction": 1
                            if extraction.directional_implication == "bullish"
                            else -1,
                            "quote": quote.model_dump(mode="json"),
                            "friction_bps": 2
                            * (
                                float(self.config.taker_fee) * 10_000
                                + float(self.config.slippage_bps)
                            ),
                        }
                    )
            if predictions:
                with suppress(SQLAlchemyError):
                    await asyncio.to_thread(self.store.save_news_predictions, stamp, predictions)
        visible_ids = {row["id"] for row in doc_rows}
        visible_ids.update(story.primary.id for story in stories if story.primary is not None)
        shadow = await asyncio.to_thread(
            assess,
            raw_target,
            stamp,
            quote,
            confirmed,
            self.store.reference,
            self.pre_event_returns,
        )
        pre_profile = float(shadow["suggested_target"])
        try:
            profile = await asyncio.to_thread(self.profile.evaluate, stamp, quote, pre_profile)
        except (SQLAlchemyError, ValueError, ArithmeticError):
            profile = {"status": "unavailable", "changed": False}
        if profile["changed"]:
            shadow["suggested_target"] = profile["after_target"]
            shadow["reason_before_market_profile"] = shadow["reason"]
            shadow["reason"] = "historical_market_conditions"
        for news_signal in news_signals:
            self.context[news_signal.expert] = news_signal
        if self.macro_context and stamp < self.macro_context.expiry_utc:
            self.context["macro"] = self.macro_context
        if quote:
            old = self.previous_flow
            if old and (old[0] != quote.inst_id or count < old[3]):
                self.flow_samples.clear()
                old = None
            old_buy, old_sell, old_count = (
                old[1:] if old and old[0] == quote.inst_id else (buy, sell, count)
            )
            self.previous_flow = (quote.inst_id, buy, sell, count)
            self.context["microstructure"] = order_flow(
                quote,
                max(0, buy - old_buy),
                max(0, sell - old_sell),
                max(0, count - old_count),
                stamp,
            )
        micro = self.context.get("microstructure")
        if micro:
            depth = None
            if 0 <= stamp.timestamp() - self.advanced_market.get("depth_observed_unix", 0) <= 90:
                micro.values.update(self.advanced_market)
                depth = self.advanced_market["depth_top5_imbalance"]
            volume = micro.values.get("trade_contracts")
            if isinstance(volume, int | float) and volume > 0 and micro.score is not None:
                if len(self.flow_samples) >= 20 and (typical := median(self.flow_samples)) > 0:
                    micro.values["volume_vs_recent_median"] = volume / typical
                self.flow_samples.append(volume)
                if quote and profile.get("status") == "ready":
                    key = (quote.inst_id, stamp.replace(minute=0, second=0, microsecond=0))
                    if self.flow_profile is None or self.flow_profile[0] != key:
                        weeks: list[float] = []
                        with suppress(SQLAlchemyError):
                            weeks = await asyncio.to_thread(
                                self.store.historical_trade_volume,
                                quote.inst_id,
                                historical_slots(stamp),
                                stamp,
                            )
                        self.flow_profile = (key, weeks)
                    baseline = self.flow_profile[1]
                    micro.values["weekly_volume_sample_weeks"] = len(baseline)
                    if len(baseline) >= 3 and (typical := median(baseline)) > 0:
                        micro.values["volume_vs_same_weekly_hour"] = volume / typical
                if depth is not None and depth * micro.score < 0:
                    micro.quality /= 2
                    micro.values["reason"] = "trade flow and sampled depth disagree"
            if micro.score is None:
                micro.values["reason"] = "no fresh eligible trade flow"
        minute_proposal = {
            "volatility": "unavailable",
            "liquidity": "unavailable",
            "trend": "unavailable",
        }
        if quote and quote.source == "OKX_EEA_PUBLIC":
            spread_bps = float((quote.ask - quote.bid) / ((quote.ask + quote.bid) / 2) * 10000)
            minute_proposal["liquidity"] = "wide_spread" if spread_bps >= 10 else "normal_spread"
            recent = tuple(self.local_strategy.prices)
            if len(recent) >= 20:
                rate = math.sqrt(
                    sum(math.log(b / a) ** 2 for a, b in zip(recent, recent[1:], strict=False))
                    / (len(recent) - 1)
                )
                minute_proposal["volatility"] = "high" if rate >= 0.005 else "ordinary"
                slope = sum(recent[-10:]) / 10 / (sum(recent) / len(recent)) - 1
                limit = max(0.0015, 3 * rate)
                minute_proposal["trend"] = (
                    "uptrend" if slope > limit else "downtrend" if slope < -limit else "range"
                )
        # A change in execution conditions reduces the evidential quality of
        # correlated intraday factors without changing the historical weights.
        signals = [
            signal
            if (signal := self.context.get(expert))
            else Signal(
                expert=expert,
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(minutes=1),
                horizon="unknown",
                availability="disabled"
                if expert == "cross_asset" and not self.config.intel_fred_key
                else "unavailable",
                values={"reason": "FRED opt-in disabled"}
                if expert == "cross_asset" and not self.config.intel_fred_key
                else {"reason": "no fresh eligible observations"},
            )
            for expert in EXPERTS
        ]
        if minute_proposal["liquidity"] == "wide_spread":
            signals = [
                signal.model_copy(
                    update={
                        "quality": signal.quality / 2,
                        "values": signal.values | {"market_gate": "wide spread"},
                    }
                )
                if signal.expert in {"microstructure", "derivatives", "crypto_breadth"}
                else signal
                for signal in signals
            ]
        directional = directional_scores(signals, stamp)
        if (
            quote
            and quote.source == "OKX_EEA_PUBLIC"
            and (
                self.calibration_instrument != quote.inst_id
                or self.calibration_checked_at is None
                or stamp - self.calibration_checked_at >= timedelta(minutes=15)
            )
        ):
            self.calibration_instrument = quote.inst_id
            self.calibration_checked_at = stamp
            try:
                self.calibration = await asyncio.to_thread(self.evaluate_outcomes, quote, stamp)
            except (SQLAlchemyError, ValueError):
                self.calibration = {"status": "unavailable", "n": 0}
            with suppress(SQLAlchemyError, ValueError):
                self.news_validation = await asyncio.to_thread(
                    self.news_forward_results, quote, stamp
                )
            with suppress(SQLAlchemyError):
                self.database_bytes = await asyncio.to_thread(self.store.database_size)
        snapshot = {
            "status": "ready",
            "mode": "shadow",
            "asof_utc": stamp.isoformat(),
            "clock_sessions": sessions(stamp),
            "regime": minute_proposal,
            "shadow": shadow,
            "composite_score": directional["net"],
            "coverage": directional["coverage"],
            "signals": directional,
            "market_profile": profile,
            "calibration": self.calibration,
            "news_validation": self.news_validation,
            "extractions": dict(self.extractions),
            "runtime_metrics": {
                "last_valid_extraction_ms": self.last_extraction_ms,
                "queue_sample_max_8": self.queue_sample,
                "database_bytes": self.database_bytes,
            },
            "experts": [s.model_dump(mode="json") for s in signals],
            "inputs": {
                "ollama": "enabled" if self.config.intel_ollama_enabled else "disabled",
                "x": "enabled" if self.social_enabled else "disabled",
                "structured_macro": "enabled" if self.config.intel_macro_path else "disabled",
                "fred": "enabled" if self.config.intel_fred_key else "disabled",
                "paper_entry_cap": "enabled"
                if self.config.intel_paper_filter_enabled
                else "disabled",
            },
            "reference_samples": len(self.local_strategy.prices),
            "reference_audit": dict(self.local_strategy.audit)
            if self.local_strategy.prices
            else {},
        }
        event_context = shadow.get("event")
        if quote and event_context and event_context["priced_in_score"] is not None:
            snapshot["decision_quote"] = quote.model_dump(mode="json")
            snapshot["friction_bps"] = 2 * (
                float(self.config.taker_fee) * 10_000 + float(self.config.slippage_bps)
            )
        await asyncio.to_thread(self.store.save, "score_events", uuid.uuid4().hex, stamp, snapshot)
        self.snapshot = snapshot | {
            "news_review": review,
            "recent_news": doc_rows,
            "news_stories": [story.model_dump(mode="json") for story in stories],
            "recent_events": [
                event.model_dump(mode="json")
                for index, event in enumerate(events)
                if event.processed_at <= stamp and (index < 15 or event.id in visible_ids)
            ],
            "sources": [s.model_dump(mode="json") for s in self.health.records.values()],
        }

    async def summary(self, instrument: str) -> dict[str, Any]:
        current = self.snapshot
        stamp = now()
        try:
            rows = await asyncio.to_thread(
                self.store.score_history, instrument, stamp - timedelta(minutes=65)
            )
        except SQLAlchemyError:
            rows = []
        points = []
        for row in rows:
            try:
                asof = datetime.fromisoformat(row["asof_utc"])
                score = row.get("signals") or directional_scores(
                    [Signal.model_validate(evidence) for evidence in row["experts"]], asof
                )
                points.append(
                    {"timestamp": asof.isoformat(), "long": score["long"], "short": score["short"]}
                )
            except (KeyError, TypeError, ValueError):
                continue
        matching = current.get("shadow", {}).get("instrument") == instrument
        outdated = (
            matching and (stamp - datetime.fromisoformat(current["asof_utc"])).total_seconds() > 90
        )
        score = None
        if matching and not outdated:
            score = directional_scores(
                [Signal.model_validate(evidence) for evidence in current["experts"]], stamp
            )
        return {
            "status": "stale"
            if outdated
            else (
                "waiting" if current["status"] == "ready" and not matching else current["status"]
            ),
            "instrument": instrument,
            "asof_utc": current.get("asof_utc") if matching else None,
            "signals": score,
            "history": points,
            "history_available": bool(rows),
            "sources": current.get("sources", []),
            "inputs": current.get("inputs", {}),
            "market_profile": current.get("market_profile") if matching else None,
        }

    async def scorer(self) -> None:
        while True:
            try:
                await self.score_once()
            except (SQLAlchemyError, ValidationError, ValueError, ArithmeticError):
                self.snapshot = {
                    "mode": "shadow",
                    "status": "unavailable",
                    "reason": "scoring_or_storage_error",
                }
            await asyncio.sleep(60)

    async def run(self) -> None:
        async with (
            httpx.AsyncClient(follow_redirects=False, trust_env=False) as client,
            httpx.AsyncClient(follow_redirects=False, trust_env=False) as model_client,
            asyncio.TaskGroup() as group,
        ):
            if self.config.feed_mode != "fixture":
                for feed in RSS_FEEDS:
                    group.create_task(self.collector(client, feed))
                group.create_task(self.bls_observations(client))
                group.create_task(self.optional_market(client))
                group.create_task(self.optional_fred(client))
                group.create_task(self.optional_social(client))
                group.create_task(self.optional_macro())
                group.create_task(self.extraction_loop(model_client))
            group.create_task(self.scorer())

    def close(self) -> None:
        self.store.close()
