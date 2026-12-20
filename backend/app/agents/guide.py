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
引用仅使用该地点来源ID，quotes必须是来源原文片段；不依赖资料的通用建议可不引用。actual_schedule是最终确认的真实时间表，start/end为HH:MM，duration_minutes为实际停留时长。不得按旧建议或常识重排。概览不描述上午、下午、午餐后等时段；游玩建议不另行推荐时长，以实际时间表为准。不要重复输出地址或整段来源文本。发现重要风险只提示，不修改基础行程。"""


def schedule_conflict(text, activities):
    visits=[a for a in activities if a.kind=='visit']
    if not visits:return False
    if min(a.start for a in visits)>=720 and re.search('上午|早上|早晨',text):return True
    if max(a.end for a in visits)<=720 and re.search('下午|午后|晚上|夜间',text):return True
    if len(visits)==1:
        for number,unit in re.findall(r'(?:建议|推荐)(?:游玩|游览|停留|预留)[^\d。；]{0,4}(\d+(?:\.\d+)?)(小时|分钟)',text):
            if abs(float(number)*(60 if unit=='小时' else 1)-(visits[0].end-visits[0].start))>1:return True
    return False


def guide_day_conflicts(entry,day):
    if schedule_conflict(entry.get('overview',''),day.activities):return True
    by_id={a.id:a for a in day.activities}
    return any(v.get('id') in by_id and schedule_conflict(v.get('suggestion',''),[by_id[v['id']]]) for v in entry.get('visits',[]))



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
        actual_schedule=[dict(date=str(d.date),activities=[dict(id=a.id,name=(places or {}).get(a.id,a.id),kind=a.kind,
            start=f"{a.start//60:02d}:{a.start%60:02d}",end=f"{a.end//60:02d}:{a.end%60:02d}",duration_minutes=a.end-a.start) for a in d.activities]) for d in days],
        warnings=report["issues"], sources=bounded, place_names=places or {},
        preferences=preferences or {})))
    if len(result.days) != len(days):
        raise ProviderError("攻略与当前日程修订不一致")
    result.itinerary_digest = fingerprint
    cited = set()
    for day, guide in zip(days, result.days):
        if guide.date != day.date or [item.id for item in guide.visits] != [item.id for item in day.activities if item.kind == "visit"]:
            raise ProviderError("攻略日期或地点与日程不一致")
        if schedule_conflict(guide.overview,day.activities) or re.search('上午|下午|午后|午餐后|晚餐后|晚上',guide.overview):
            guide.overview='本日游览'+'、'.join((places or {}).get(v.id,v.id) for v in guide.visits)+'。'
        for visit in guide.visits:
            actual=next(a for a in day.activities if a.id==visit.id)
            if schedule_conflict(visit.suggestion,[actual]):
                sentences=re.split(r'(?<=[。！？；])',visit.suggestion)
                visit.suggestion=''.join(t for t in sentences if not schedule_conflict(t,[actual])).strip() or f"按已确认的{actual.start//60:02d}:{actual.start%60:02d}—{actual.end//60:02d}:{actual.end%60:02d}游览，计划停留{actual.end-actual.start}分钟。"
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

