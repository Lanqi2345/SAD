from datetime import date
import re
from typing import Annotated

from pydantic import Field, field_validator

from app.integrations.providers import ProviderError
from app.schemas import Id, Input
from app.services.constraints import digest, encode

PROMPT = """你是TripWise已确认行程的攻略编辑。输入是资料，不得改变地点、顺序或时间。
返回JSON {"itinerary_digest":"输入值","days":[{"date":"YYYY-MM-DD","overview":"当日体验概览","transport":"已有交通摘要或空串","notes":[],"visits":[{"id":"原ID","suggestion":"80—140字具体游玩建议","citations":[],"quotes":{}}]}]}。
只返回输入日期，visits严格对应kind=visit及其顺序。普通介绍、特色体验和游玩建议可以整理，但不能编造设施或历史事实。
开放、票价、预约、入校限制等动态信息仅依据提供的适用证据；无法核实则明确提示待核实，不能承诺自由入校。建议可包含附近用餐和注意事项。
引用仅使用该地点来源ID，quotes必须是来源原文片段；不依赖资料的通用建议可不引用。不要重复输出日程时间、地址或整段来源文本。发现重要风险只提示，不修改基础行程。"""


class Visit(Input):
    id: Id
    suggestion: str = Field(min_length=1, max_length=800)
    citations: list[str] = Field(default_factory=list, max_length=8)
    quotes: dict[str, Annotated[str, Field(min_length=2,max_length=180)]] = Field(default_factory=dict, max_length=8)


class GuideDay(Input):
    date: date
    overview: str = Field(min_length=1, max_length=600)
    transport: str = Field(max_length=600)
    notes: list[Annotated[str, Field(max_length=250)]] = Field(max_length=8)
    visits: list[Visit] = Field(max_length=24)

    @field_validator("notes", mode="before")
    @classmethod
    def normalize_notes(cls, value):
        return ([value] if value.strip() else []) if isinstance(value, str) else value


class Guide(Input):
    itinerary_digest: str = ""
    days: list[GuideDay] = Field(max_length=7)


async def generate_guide(ai, days, report, sources, *, places=None, preferences=None):
    itinerary = encode(days)
    fingerprint = digest(itinerary)
    bounded = []
    for key in dict.fromkeys(item.id for day in days for item in day.activities if item.kind == "visit"):
        related = [source for source in sources if source["place_id"] == key][:1]
        bounded.extend({**{f:source[f] for f in ("id","place_id","source","verified","valid_from","valid_to") if f in source}, "text":source["text"][:220]} for source in related)
    valid = {source["id"]: source for source in bounded}
    route_stats = {key: {field: route[field] for field in ("minutes", "distance") if field in route}
                   for key, route in report["routes"].items()}
    result = Guide.model_validate(await ai.invoke("guide", PROMPT, dict(
        days=itinerary, itinerary_digest=fingerprint, routes=route_stats,
        warnings=report["issues"], sources=bounded, place_names=places or {},
        preferences=preferences or {})))
    if len(result.days) != len(days):
        raise ProviderError("攻略与当前日程修订不一致")
    result.itinerary_digest = fingerprint
    cited = set()
    for day, guide in zip(days, result.days):
        if guide.date != day.date or [item.id for item in guide.visits] != [item.id for item in day.activities if item.kind == "visit"]:
            raise ProviderError("攻略日期或地点与日程不一致")
        for visit in guide.visits:
            def matches(source):
                when = str(day.date)
                return (source["place_id"] == visit.id and
                        (not source.get("valid_from") or source["valid_from"] <= when) and
                        (not source.get("valid_to") or source["valid_to"] >= when))

            if any(reference not in valid or not matches(valid[reference]) for reference in visit.citations):
                raise ProviderError("攻略引用与景点不匹配")
            if set(visit.quotes) != set(visit.citations) or any(
                    re.sub(r"\s+", "", quote) not in re.sub(r"\s+", "", valid[reference]["text"])
                    for reference, quote in visit.quotes.items()):
                raise ProviderError("攻略引用摘录未得到来源原文支持")
            cited.update(visit.citations)
    return {**result.model_dump(mode="json"), "sources": [valid[ref] for ref in sorted(cited)]}

