import asyncio
import math
import uuid
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from xml.etree.ElementTree import ParseError

import httpx
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from btc_os.config import Settings
from btc_os.domain import Quote, now
from btc_os.engine import ReferenceStrategy
from btc_os.intel.context import (
    EXPERTS,
    FRED_SERIES,
    directional_scores,
    finite,
    order_flow,
    sessions,
)
from btc_os.intel.models import Event, Expert, Signal
from btc_os.intel.optional import read_macro, x_documents
from btc_os.intel.profile import MarketProfile
from btc_os.intel.sources import (
    MODEL,
    OLLAMA_URL,
    RSS_FEEDS,
    Feed,
    HealthTracker,
    extract,
    parse_feed,
    retrieve,
)
from btc_os.intel.store import IntelStore
from btc_os.intel.timing import assess

MarketState = tuple[Quote | None, float, float, int]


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
        self.last_eth_btc: tuple[datetime, float] | None = None
        self.advanced_market: dict[str, float] = {}
        self.previous_flow: tuple[str, float, float, int] | None = None
        self.local_strategy = ReferenceStrategy()
        self.last_quote: datetime | None = None
        self.strategy_instrument: str | None = None
        self.model_identity = MODEL
        self.model_checked_at: datetime | None = None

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
                    client, feed.url, {"If-None-Match": state.etag} if state.etag else None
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
            await asyncio.sleep(
                self.config.intel_news_poll_seconds * min(8, 2 ** min(state.failures, 3))
            )

    async def extraction_loop(self, client: httpx.AsyncClient) -> None:
        if not self.config.intel_ollama_enabled:
            return
        while True:
            self.wake.clear()
            delay = 30
            try:
                items = await asyncio.to_thread(self.store.pending, now() - timedelta(hours=24), 8)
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
                        item, _ = await extract(
                            client,
                            doc.title,
                            doc.excerpt,
                            cpu_only=self.config.intel_ollama_cpu_only,
                        )
                    except httpx.HTTPStatusError as exc:
                        # Provider errors leave documents durable and pending for retry.
                        await self.report("ollama", False, f"http_{exc.response.status_code}")
                        delay = 90
                        break
                    except (httpx.HTTPError, TimeoutError):
                        await self.report("ollama", False, "offline_or_timeout")
                        delay = 90
                        break
                    except (ValidationError, ValueError, KeyError, TypeError):
                        event = Event(
                            id=doc.id,
                            document=doc,
                            processed_at=now(),
                            expires_at=stamp,
                            model_version=self.model_identity,
                            status="quarantine",
                            reason="invalid_extraction",
                        )
                    else:
                        event = Event(
                            id=doc.id,
                            document=doc,
                            processed_at=now(),
                            expires_at=(doc.published_at or doc.first_seen_at)
                            + timedelta(hours=24),
                            model_version=self.model_identity,
                            status="valid",
                            extraction=item,
                        )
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
                candidates = [row for row in rows if row.scheduled_utc <= stamp + timedelta(days=1)]
                newest = max(
                    candidates, key=lambda row: (row.scheduled_utc, row.revision), default=None
                )
                if newest is not None:
                    published = newest.published_at is not None and newest.published_at <= stamp
                    self.macro_context = Signal(
                        expert="macro",
                        asof_utc=stamp,
                        expiry_utc=stamp + timedelta(minutes=5),
                        horizon="scheduled",
                        availability="delayed",
                        evidence_count=len(candidates),
                        values={
                            "source": newest.source,
                            "series": newest.series,
                            "release_id": newest.release_id,
                            "revision": newest.revision,
                            "scheduled_utc": newest.scheduled_utc.isoformat(),
                            "actual": newest.actual if published else None,
                            "consensus": newest.consensus
                            if newest.consensus_asof and newest.consensus_asof <= stamp
                            else None,
                            "previous": newest.previous if published else None,
                            "surprise": newest.surprise(stamp),
                        },
                    )
                await self.report("structured_macro", bool(candidates), "configured_snapshot")
            except (OSError, ValueError, ValidationError):
                await self.report("structured_macro", False, "invalid_or_missing_snapshot")
            await asyncio.sleep(120)

    async def optional_fred(self, client: httpx.AsyncClient) -> None:
        if not self.config.intel_fred_key:
            return
        while True:
            stamp = now()
            values: dict[str, float | int | str | None] = {}
            failures = 0
            for key, name in FRED_SERIES.items():
                try:
                    response = await client.get(
                        "https://api.stlouisfed.org/fred/series/observations",
                        params={
                            "api_key": self.config.intel_fred_key.get_secret_value(),
                            "series_id": key,
                            "file_type": "json",
                            "sort_order": "desc",
                            "limit": 4,
                        },
                        timeout=10,
                    )
                    response.raise_for_status()
                    rows = [r for r in response.json()["observations"] if r["value"] != "."]
                    values[name] = finite(rows[0]["value"])
                    values[name + " date"] = rows[0]["date"]
                    if len(rows) >= 2:
                        values[name + " change"] = round(
                            finite(rows[0]["value"]) - finite(rows[1]["value"]), 6
                        )
                except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
                    failures += 1
                await asyncio.sleep(0.5)
            self.context["cross_asset"] = Signal(
                expert="cross_asset",
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(hours=6),
                horizon="daily",
                availability=("market_closed" if stamp.weekday() >= 5 else "delayed")
                if values
                else "unavailable",
                evidence_count=len(FRED_SERIES) - failures,
                values=values
                | {"source": "FRED", "availability_basis": "observation date; daily series"},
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
                    self.derivatives(client, quote), self.breadth(client), self.depth(client, quote)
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
            values["last_mark_basis_bps"] = (float(quote.last) / mark - 1) * 10000
        # The mark differential is not a spot basis. Indicative funding is contextual.
        self.context["derivatives"] = Signal(
            expert="derivatives",
            asof_utc=stamp,
            expiry_utc=stamp + timedelta(minutes=3),
            horizon="snapshot",
            availability="real_time" if count else "unavailable",
            evidence_count=count,
            values=values,
        )
        await self.report("okx_derivatives", count > 0, f"{count}/3 fields present")

    async def breadth(self, client: httpx.AsyncClient) -> None:
        stamp = now()
        values: dict[str, float | int | str | None] = {}
        for inst in ("ETH-BTC", "USDC-USDT"):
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
        if isinstance(eth_btc, float):
            previous = self.last_eth_btc
            self.last_eth_btc = (stamp, eth_btc)
            if previous and stamp - previous[0] <= timedelta(minutes=3):
                values["eth_btc_change_bps"] = (eth_btc / previous[1] - 1) * 10000
        stable = values.get("USDC-USDT")
        if isinstance(stable, float):
            values["stablecoin_relative_deviation_bps"] = (stable - 1) * 10000
        self.context["crypto_breadth"] = Signal(
            expert="crypto_breadth",
            asof_utc=stamp,
            expiry_utc=stamp + timedelta(minutes=3),
            horizon="snapshot",
            availability="real_time" if values else "unavailable",
            evidence_count=len(values),
            values=values | {"source": "OKX_EEA_PUBLIC"},
        )
        await self.report("okx_breadth", bool(values), f"{len(values)}/2 instruments present")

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

    def news_signals(self, events: list[Event], stamp: datetime) -> list[Signal]:
        valid = [
            event
            for event in events
            if event.status == "valid"
            and event.processed_at <= stamp < event.expires_at
            and event.document.verified_source
            and event.document.published_at is not None
            and event.document.published_at <= event.document.first_seen_at
        ]
        news = [
            event
            for event in valid
            if event.extraction
            and event.extraction.event_type != "macro"
            and event.extraction.asset_scope != "unrelated"
            and event.extraction.relevance >= 0.5
            and event.extraction.extraction_reliability >= 0.5
            and event.extraction.directional_implication in {"bullish", "bearish"}
        ]
        latest = next(iter(news), None)
        direction = (
            latest.extraction.directional_implication if latest and latest.extraction else None
        )
        quality = (
            min(latest.extraction.relevance, latest.extraction.extraction_reliability)
            if latest and latest.extraction
            else 0
        )
        macro = [
            event for event in valid if event.extraction and event.extraction.event_type == "macro"
        ]
        return [
            Signal(
                expert="macro",
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(minutes=5),
                horizon="release",
                availability="delayed" if macro else "unavailable",
                evidence_count=len(macro),
                supporting_event_ids=[e.id for e in macro[:10]],
                values={"consensus": None, "surprise": None, "source": "official RSS"},
            ),
            Signal(
                expert="news",
                asof_utc=latest.processed_at if latest else stamp,
                expiry_utc=latest.expires_at if latest else stamp + timedelta(minutes=5),
                horizon="event",
                availability="delayed" if news else "unavailable",
                score={"bullish": 1.0, "bearish": -1.0}.get(direction or "") if latest else None,
                quality=quality,
                evidence_count=len({event.document.event_key for event in news}),
                supporting_event_ids=[latest.id] if latest else [],
                values={"source": latest.document.source} if latest else {},
            ),
        ]

    async def score_once(self) -> None:
        stamp = now()
        quote, buy, sell, count = self.market()
        raw_target = self.reference_target(quote, stamp)
        (doc_rows, stories), event_rows = await asyncio.gather(
            asyncio.to_thread(self.store.news_timeline, stamp, 15),
            asyncio.to_thread(self.store.recent, "structured_events", 60),
        )
        events = [Event.model_validate(item) for item in event_rows]
        visible_ids = {row["id"] for row in doc_rows}
        visible_ids.update(story.primary.id for story in stories if story.primary is not None)
        shadow = await asyncio.to_thread(
            assess, raw_target, stamp, quote, events, self.store.reference, self.pre_event_returns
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
        for news_signal in self.news_signals(events, stamp):
            self.context[news_signal.expert] = news_signal
        if self.macro_context and stamp < self.macro_context.expiry_utc:
            self.context["macro"] = self.macro_context
        if quote:
            old = self.previous_flow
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
        if micro and stamp.timestamp() - self.advanced_market.get("depth_observed_unix", 0) <= 90:
            micro.values.update(self.advanced_market)
        minute_proposal = {
            "volatility": "unavailable",
            "liquidity": "unavailable",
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
        signals = [
            signal
            if (signal := self.context.get(expert))
            else Signal(
                expert=expert,
                asof_utc=stamp,
                expiry_utc=stamp + timedelta(minutes=1),
                horizon="unknown",
                availability="unavailable",
            )
            for expert in EXPERTS
        ]
        directional = directional_scores(signals, stamp)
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
            "calibration": {"status": "insufficient_observations", "n": 0},
            "experts": [s.model_dump(mode="json") for s in signals],
            "inputs": {
                "ollama": "enabled" if self.config.intel_ollama_enabled else "disabled",
                "x": "enabled" if self.social_enabled else "disabled",
                "structured_macro": "enabled" if self.config.intel_macro_path else "disabled",
                "fred": "enabled" if self.config.intel_fred_key else "disabled",
            },
            "reference_samples": len(self.local_strategy.prices),
        }
        await asyncio.to_thread(self.store.save, "score_events", uuid.uuid4().hex, stamp, snapshot)
        self.snapshot = snapshot | {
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
                group.create_task(self.optional_market(client))
                group.create_task(self.optional_fred(client))
                group.create_task(self.optional_social(client))
                group.create_task(self.optional_macro())
                group.create_task(self.extraction_loop(model_client))
            group.create_task(self.scorer())

    def close(self) -> None:
        self.store.close()
