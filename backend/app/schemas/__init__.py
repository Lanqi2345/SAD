from datetime import date, datetime, timedelta
from typing import Annotated, Literal
import re

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Id = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,80}$")]
Minute = Annotated[int, Field(strict=True, ge=0, le=1439)]
Revision = Annotated[int, Field(ge=0)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Credentials(Input):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: Annotated[str, StringConstraints(strip_whitespace=False, min_length=10, max_length=128)]


class Register(Credentials):
    nickname: str = Field(min_length=1, max_length=60)


class Preferences(Input):
    start: Minute = 540
    end: Minute = 1080
    style: Literal["relaxed", "balanced", "packed"] = "balanced"
    mode: Literal["transit", "walking", "taxi"] = "transit"
    interests: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(default_factory=list, max_length=12)
    request: str = Field(default="", max_length=1000)
    travelers: int = Field(default=1, exclude=True)
    budget: int | None = Field(default=None, exclude=True)
    excluded: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=40)
    alternative_modes: list[Literal["walking", "transit", "taxi", "cycling"]] = Field(default_factory=list, max_length=4)

    @model_validator(mode="before")
    @classmethod
    def legacy_preferences(cls, value):
        if isinstance(value, dict):
            value = {**value, "travelers": 1, "budget": None}
            if value.get("style") == "deep": value["style"] = "balanced"
        return value

    @model_validator(mode="after")
    def time_window(self):
        if self.end - self.start < 60:
            raise ValueError("每日时间窗至少一小时")
        return self


class Profile(Input):
    nickname: str = Field(min_length=1, max_length=60)
    preferences: Preferences


class Activity(Input):
    id: Id
    kind: Literal["visit", "rest"] = "visit"
    start: Minute
    end: Minute
    locked: bool = False
    note: str = Field(default="", max_length=300)


class Day(Input):
    date: date
    activities: list[Activity] = Field(max_length=24)


class Anchor(Activity):
    date: date
    kind: Literal["visit"] = "visit"
    locked: Literal[True] = True


class TripInput(Preferences):
    name: str = Field(min_length=1, max_length=60)
    city: str = Field(min_length=1, max_length=40)
    first: date
    last: date
    choices: dict[Id, Literal["required", "preferred"]] = Field(default_factory=dict, max_length=40)
    choice_order: list[Id] = Field(default_factory=list, max_length=40)
    arrival: Minute | None = Field(default=None, exclude=True)
    departure: Minute | None = Field(default=None, exclude=True)
    accommodation: str = Field(default="", exclude=True)
    fixed: list[Anchor] = Field(default_factory=list, max_length=24)

    @model_validator(mode="before")
    @classmethod
    def ignore_legacy_boundaries(cls, value):
        if isinstance(value, dict):
            return {**value, "arrival": None, "departure": None, "accommodation": ""}
        return value

    def window(self, day):
        return self.start, self.end

    @property
    def dates(self):
        return [self.first + timedelta(days=i) for i in range((self.last - self.first).days + 1)]

    @model_validator(mode="after")
    def visit_dates(self):
        self.choice_order = list(dict.fromkeys([key for key in self.choice_order if key in self.choices] + list(self.choices)))
        if not 0 <= (self.last - self.first).days <= 6:
            raise ValueError("请选择连续 1–7 天")
        if any(self.window(day)[1] <= self.window(day)[0] for day in self.dates):
            raise ValueError("每日活动时间必须有效")
        if len({item.id for item in self.fixed}) != len(self.fixed):
            raise ValueError("固定活动地点不能重复")
        if any(item.date not in self.dates or not self.window(item.date)[0] <= item.start < item.end <= self.window(item.date)[1]
               or item.end - item.start < 30 for item in self.fixed):
            raise ValueError("固定活动必须位于日期和每日时间窗内，且至少 30 分钟")
        return self


class TripUpdate(TripInput):
    input_revision: Revision


class Version(Input):
    input_revision: Revision
    revision: Revision


class Candidate(Input):
    days: list[Day] = Field(min_length=1, max_length=7)


class ManualOpening(Input):
    date: date
    place_id: Id
    start: Minute
    end: Minute
    source: str = Field(default="", max_length=300)


class Edit(Version, Candidate):
    refresh_routes: bool = False
    manual_opening: list[ManualOpening] | None = Field(default=None, max_length=168)
    preview_job_id: Id | None = None


class Generate(Version):
    preview_job_id: Id | None = None
    draft_days: list[Day] | None = Field(default=None, max_length=7)
    excluded_place_ids: list[Id] = Field(default_factory=list, max_length=168)
    scope: list[date] = Field(default_factory=list, max_length=7)
    activity_ids: list[Id] = Field(default_factory=list, max_length=24)


class GuideRequest(Version):
    scope: list[date] = Field(default_factory=list, max_length=7)
    place_ids: list[Id] = Field(default_factory=list, max_length=24)


class Confirm(Version):
    report_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    key: Id
    acknowledged: list[str] = Field(default_factory=list, max_length=200)
    replace: bool = False
    acknowledge_all: bool = False
    note: str = Field(default="", max_length=300)


class Window(Input):
    start: Minute
    end: Minute
    last_entry: Minute | None = None

    @model_validator(mode="after")
    def bounds(self):
        if self.end <= self.start or (self.last_entry is not None and not self.start <= self.last_entry <= self.end):
            raise ValueError("开放时段无效")
        return self


class Facts(Input):
    hours: dict[Literal["0", "1", "2", "3", "4", "5", "6"], list[Window]] = Field(default_factory=dict)
    closed_dates: list[date] = Field(default_factory=list)
    booking_required: bool | None = None
    booking_note: str = Field(default="", max_length=500)
    tags: list[str] = Field(default_factory=list, max_length=20)


class KnowledgeInput(Input):
    title: str = Field(min_length=1, max_length=160)
    content: str = Field(min_length=1, max_length=30000)
    source: str = Field(min_length=1, max_length=500)
    version: Annotated[int, Field(ge=1)]
    verified: bool = False
    valid_from: date | None = None
    valid_to: date | None = None
    facts: Facts = Field(default_factory=Facts)

    @model_validator(mode="after")
    def source_and_dates(self):
        if self.valid_from and self.valid_to and self.valid_to < self.valid_from:
            raise ValueError("资料适用日期顺序无效")
        if self.verified and (not re.fullmatch(r"https://[^\s]+", self.source)
                              or not self.valid_from or not self.valid_to):
            raise ValueError("核实资料需要 HTTPS 来源和完整适用日期")
        return self


class PlaceInput(Input):
    details: dict = Field(default_factory=dict)
    id: Id
    city: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=60)
    aliases: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(default_factory=list, max_length=12)
    map_poi: Id | None = None
    minimum_stay: int = Field(ge=30, le=720, default=30)
    suggested_stay: int = Field(ge=30, le=720)

    @model_validator(mode="after")
    def stay(self):
        if self.suggested_stay < self.minimum_stay:
            raise ValueError("建议停留时间不得少于最短停留时间")
        return self


class FeedbackInput(Input):
    content: str = Field(min_length=1, max_length=1000)


class UserStatus(Input):
    active: bool



class AccountView(Input):
    id: str
    email: str
    nickname: str
    preferences: dict
    admin: bool


class SnapshotView(Input):
    revision: int
    input_revision: int
    days: list[Day]
    report: dict
    guide: dict | None
    confirmed_at: datetime | None


class TripView(TripInput):
    id: str
    input_revision: int


class TripListItem(TripView):
    plan_status: Literal["pending", "draft", "confirmed", "changed"]


class TripDetail(TripView):
    draft: SnapshotView | None
    formal: SnapshotView | None


class ProposedActivity(Input):
    """Unverified AI proposal. IDs are only accepted for user-specified places."""
    id: Id | None = None
    name: str = Field(min_length=1, max_length=120)
    location_name: str = Field(default="", max_length=120)
    city: str = Field(default="", max_length=40)
    district: str = Field(default="", max_length=80)
    activity_type: Literal["sightseeing", "meal", "rest", "transport", "free"] = "sightseeing"
    suggested_start: Minute
    suggested_end: Minute
    preferred_duration_minutes: int = Field(ge=1, le=720)
    minimum_duration_minutes: int = Field(ge=1, le=720)
    # Untrusted model estimate; implausible values are diagnostic, never route facts.
    estimated_transfer_from_previous_minutes: int | None = None
    preferred_time_window: dict[Literal["start", "end"], Minute] | None = None
    time_constraint_type: Literal["hard", "recommended", "flexible"] = "flexible"
    experience_intent: str = Field(default="", max_length=200)
    priority: Literal["high", "normal", "optional"] = "normal"
    required: bool = False
    reason: str = Field(default="", max_length=300)

    @model_validator(mode="before")
    @classmethod
    def parse_clock(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            def minute(value):
                if isinstance(value, str) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                    hour, minutes = map(int, value.split(":"))
                    return hour * 60 + minutes
                return value
            for key in ("suggested_start", "suggested_end"):
                data[key] = minute(data.get(key))
            if isinstance(data.get("preferred_time_window"), dict):
                data["preferred_time_window"] = {key: minute(value) for key, value in data["preferred_time_window"].items()}
        return data

    @model_validator(mode="after")
    def bounds(self):
        # Range/order feasibility is checked per day, not by rejecting the whole proposal.
        if self.preferred_time_window is not None and set(self.preferred_time_window) != {"start", "end"}:
            raise ValueError("推荐时间窗无效")
        return self


class ProposedDay(Input):
    date: date
    theme: str = Field(min_length=1, max_length=100)
    main_area: str = Field(default="", max_length=120)
    reason: str = Field(default="", max_length=300)
    activities: list[ProposedActivity] = Field(max_length=24)


class ProposedPlan(Input):
    days: list[ProposedDay] = Field(min_length=1, max_length=7)
