import hashlib
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Expert = Literal["macro", "cross_asset", "microstructure", "derivatives", "news", "crypto_breadth"]
Direction = Literal["bullish", "bearish", "neutral", "uncertain"]
Availability = Literal["real_time", "delayed", "market_closed", "unavailable", "disabled"]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Document(Record):
    id: str
    event_key: str
    source: str
    url: str
    title: str
    excerpt: str
    published_at: AwareDatetime | None
    first_seen_at: AwareDatetime
    verified_source: bool
    revision: int = Field(default=0, ge=0)
    novelty: Literal["original", "revision_or_repost"] = "original"
    primary_reference: str | None = None
    ambiguous_reference: bool = False


def news_event_key(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


class NewsStory(Record):
    key: str
    primary: Document | None
    documents: list[Document]
    coverage_sources: list[str]
    associations: dict[str, str] = Field(default_factory=dict)


class Extraction(Record):
    event_type: Literal["macro", "regulation", "security", "flows", "market", "other"]
    asset_scope: Literal["BTC", "crypto", "cross_asset", "unrelated"]
    directional_implication: Direction
    relevance: float = Field(ge=0, le=1)
    extraction_reliability: float = Field(ge=0, le=1)
    quoted_claim: str = Field(max_length=280)
    uncertainty_reason: str = Field(max_length=180)


class Event(Record):
    id: str
    document: Document
    processed_at: AwareDatetime
    expires_at: AwareDatetime
    model_version: str
    status: Literal["valid", "quarantine"]
    extraction: Extraction | None = None
    reason: str | None = None


class Signal(Record):
    expert: Expert
    asof_utc: AwareDatetime
    expiry_utc: AwareDatetime
    horizon: str
    model_version: str = "r2-shadow-1"
    availability: Availability
    score: float | None = Field(default=None, ge=-1, le=1)
    quality: float = Field(default=0, ge=0, le=1)
    evidence_count: int = Field(default=0, ge=0)
    supporting_event_ids: list[str] = Field(default_factory=list)
    values: dict[str, float | int | str | None] = Field(default_factory=dict)


class SourceHealth(Record):
    source: str
    updated_at: datetime
    state: Literal["ready", "degraded", "unavailable", "disabled"]
    successes: int = 0
    errors: int = 0
    consecutive_errors: int = 0
    detail: str = ""
