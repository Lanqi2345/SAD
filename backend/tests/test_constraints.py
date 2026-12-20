from datetime import date

from tripwise_fixtures import inputs, places
from app.agents.planning import rule_seed
from app.schemas import Activity, Day
from app.services.constraints import repair_times, validate


def evidence(*keys, day="2027-04-03", windows=None):
    return {(day, key): [{"source": "https://example.test/source", "facts": {
        "hours": {"5": windows if windows is not None else [{"start": 540, "end": 1080}]},
        "closed_dates": [], "booking_required": False}}] for key in keys}


def day(*activities):
    return Day(date=date(2027, 4, 3), activities=[
        Activity(id=key, start=start, end=end, locked=locked) for key, start, end, locked in activities])


def codes(report):
    # These tests isolate execution/evidence constraints; pace policy has separate tests.
    return {item["code"] for item in report["issues"] if not item["key"].startswith("experience:")}


def test_unknown_evidence_does_not_pass():
    trip = inputs()
    report = validate(trip, [day(("a", 540, 600, False), ("b", 620, 665, False))], places(), {}, {}, {"a": {}, "b": {}})
    assert codes(report) == {"opening_unknown", "route_unknown"}
    assert report["status"] == "unverified"


def test_constraints_and_route_repair():
    trip = inputs()
    days = [day(("a", 540, 600, False), ("b", 610, 655, False))]
    routes = {"2027-04-03/a/b": {"minutes": 30}}
    report = validate(trip, days, places(), evidence("a", "b"), routes, {"a": {}, "b": {}})
    assert codes(report) == {"travel"}
    assert report["status"] == "invalid"
    repaired = repair_times(trip, days, routes, [])
    assert repaired[0].activities[1].start == 630
    assert validate(trip, repaired, places(), evidence("a", "b"), routes, {"a": {}, "b": {}})["status"] == "valid"


def test_duplicate_missing_required_outside_hours_and_fixed():
    trip = inputs(choices={"b": "required"}, fixed=[{"id": "b", "date": "2027-04-03", "start": 620, "end": 680}])
    days = [day(("a", 530, 550, False), ("a", 545, 600, False))]
    report = validate(trip, days, places(), evidence("a", windows=[]), {}, {"a": {}})
    assert {"duplicate", "required", "opening", "fixed", "overlap", "stay"}.issubset(codes(report))


def test_repair_and_rule_seed_preserve_lock_and_other_day():
    trip = inputs(last="2027-04-04", interests=["历史文化"])
    locked = day(("a", 600, 650, True))
    other = Day(date=date(2027, 4, 4), activities=[Activity(id="b", start=540, end=600)])
    base = [locked, other]
    result = rule_seed(trip, places(), {}, base, [locked.date], {})
    assert result == base
    changed = [locked, other.model_copy(update={"activities": []})]
    report = validate(trip, changed, places(), {}, {}, {}, base, [locked.date])
    assert "scope" in codes(report)


def test_rule_seed_interest_affects_ranking():
    history = rule_seed(inputs(interests=["历史文化"]), places(), {}, [], [], {})
    nature = rule_seed(inputs(interests=["自然风光"]), places(), {}, [], [], {})
    assert history[0].activities[0].id == "a"
    assert nature[0].activities[0].id == "b"


def test_activity_scope_protects_unselected_slots_and_requires_target_activity():
    trip = inputs()
    before = [day(("a", 540, 600, False), ("b", 640, 700, False))]
    after = [day(("b", 690, 750, False))]
    report = validate(trip, after, places(), evidence("a", "b"), {}, {"a": {}, "b": {}},
                      before, [before[0].date], mutable_ids=["a"])
    assert {issue["place_id"] for issue in report["issues"] if issue["code"] == "activity_scope"} == {"a", "b"}

def test_rest_does_not_consume_route_gap_as_free_travel_time():
    trip = inputs()
    plan = day(("a", 540, 600, False), ("b", 650, 710, False))
    plan.activities.append(Activity(id="rest-lunch", kind="rest", start=605, end=635))
    routes = {"2027-04-03/a/b": {"minutes": 30}}
    report = validate(trip, [plan], places(), evidence("a", "b"), routes, {"a": {}, "b": {}})
    assert codes(report) == {"travel"}
    repaired = repair_times(trip, [plan], routes, [])
    assert repaired[0].activities[-1].start == 660
    assert validate(trip, repaired, places(), evidence("a", "b"), routes, {"a": {}, "b": {}})["status"] == "valid"

def test_scoped_replan_rejects_other_day_change_and_keeps_valid_candidate_preview():
    import asyncio
    from app.agents.planning import generate

    trip = inputs(last="2027-04-04")
    first = day(("a", 540, 600, False))
    second = Day(date=date(2027, 4, 4), activities=[Activity(id="b", start=540, end=600)])

    class AI:
        async def invoke(self, purpose, prompt, context):
            return {"days": [
                {"date": str(first.date), "activities": [{"id":"a", "start":600, "end":660}]},
                {"date": str(second.date), "activities": [{"id":"b", "start":540 if purpose=="repair" else 600,
                                                          "end":600 if purpose=="repair" else 660}]},
            ]}

    accepted, report = asyncio.run(generate(None, AI(), trip, places(), {}, [first, second], [first.date],
                                            [], {"a":{}, "b":{}}, ["a"]))
    assert accepted is None
    assert report["status"] == "unverified"
    assert report["generation_mode"] == "model_repair"
    assert report["preview_days"][0]["activities"][0]["start"] == 600
    assert report["preview_days"][1] == second.model_dump(mode="json")

def test_reschedule_day_moves_before_locked_rest_and_extends_short_visit():
    from app.agents.planning import reschedule_day

    trip = inputs()
    original = day(("a", 735, 820, False), ("b", 875, 895, False))
    rest = Activity(id="rest-break", kind="rest", start=810, end=870, locked=True)
    original.activities.insert(1, rest)
    routes = {"2027-04-03/a/b": {"minutes": 30}}
    result = reschedule_day(trip, original, routes, places(), {}, ["a", "b"])
    first, locked, last = result.activities
    assert first.end <= rest.start
    assert locked == rest
    assert last.end - last.start >= 30
    assert last.start - first.end - 60 >= 30
    report = validate(trip, [result], places(), {}, routes, {"a": {}, "b": {}},
                      [original], [original.date], mutable_ids=["a", "b"])
    assert codes(report) == {"opening_unknown"}

def test_scoped_replan_moves_visit_after_locked_break():
    import asyncio
    from app.agents.planning import generate

    trip = inputs()
    original = day(("a", 540, 635, False), ("b", 686, 786, False))
    rest = Activity(id="rest-lunch", kind="rest", start=726, end=786, locked=True)
    original.activities.append(rest)
    locations = {"a": {"coordinates": [120, 30]}, "b": {"coordinates": [121, 30]}}

    class Map:
        async def route(self, *args):
            return {"minutes": 51, "distance": 1000}

    class AI:
        async def invoke(self, *args):
            raise AssertionError("局部规则应先找到可行方案")

    accepted, report = asyncio.run(generate(
        Map(), AI(), trip, places(), {}, [original], [original.date], [], locations, ["a", "b"]))
    assert accepted is None
    first, lunch, last = report["preview_days"][0]["activities"]
    assert first["id"] == "a"
    assert lunch == rest.model_dump(mode="json")
    assert last["id"] == "b" and last["start"] >= rest.end
    assert last["start"] - first["end"] - 60 >= 51
    assert codes(report) == {"opening_unknown"}


def test_initial_generation_fills_empty_dates_even_without_selected_places():
    import asyncio
    from app.agents.planning import generate

    trip = inputs(last="2027-04-04")
    catalog = places()

    class AI:
        async def invoke(self, purpose, prompt, context):
            return {"days": [
                {"date": "2027-04-03", "activities": [{"id":"a", "start":540, "end":600}]},
                {"date": "2027-04-04", "activities": []},
            ]}

    accepted, report = asyncio.run(generate(None, AI(), trip, catalog, {}, [], [], [],
                                            {key: {} for key in catalog}))
    assert accepted is None
    assert report["status"] == "unverified"
    assert [[activity["id"] for activity in day["activities"]] for day in report["preview_days"]] == [["a"], ["b"]]

def test_imported_mountain_requires_longer_visit_and_dining_spacing_is_checked():
    catalog = {
        "a": {**places()["a"], "name": "青城山景区", "category": "高德地点"},
        "b": {**places()["b"], "name": "巷口小吃", "category": "高德地点"},
        "c": {**places()["b"], "id": "c", "name": "老街火锅", "category": "高德地点"},
    }
    plan = day(("a", 540, 590, False), ("b", 720, 760, False), ("c", 775, 830, False))
    routes = {"2027-04-03/a/b": {"minutes": 20}, "2027-04-03/b/c": {"minutes": 10}}
    locations = {key: {} for key in catalog}
    report = validate(inputs(), [plan], catalog, evidence(*catalog), routes, locations, generation=True)
    assert {"stay", "dining_spacing"}.issubset(codes(report))
    spacing = next(issue for issue in report["issues"] if issue["code"] == "dining_spacing")
    assert spacing["severity"] == "error" and spacing["place_id"] == "c"
    trip = inputs(choices={"b": "required", "c": "required"})
    report = validate(trip, [plan], catalog, evidence(*catalog), routes, locations, generation=True)
    assert next(issue for issue in report["issues"] if issue["code"] == "dining_spacing")["severity"] == "warning"


def test_initial_generation_fills_toward_selected_pace():
    import asyncio
    from app.agents.planning import generate

    catalog = {key: {**places()["a"], "id": key, "name": "独立公园"+key} for key in "abcd"}
    locations = {key: {"coordinates": [120, 30]} for key in catalog}

    class Map:
        async def route(self, *args):
            return {"minutes": 8, "distance": 500}

    class AI:
        async def invoke(self, purpose, prompt, context):
            return {"days": [{"date": "2027-04-03", "activities": [{"id":"a", "start":540, "end":600}]}]}

    results = []
    for style in ("relaxed", "packed"):
        trip = inputs(style=style, choices={"a": "required"})
        days, report = asyncio.run(generate(
            Map(), AI(), trip, catalog, evidence(*catalog), [], [], [], locations))
        assert report["status"] == "valid"
        results.append(days[0].activities)
    relaxed, packed = results
    assert len(relaxed) == 2 and len(packed) == 4
    assert relaxed[0].id == packed[0].id == "a"
    assert relaxed[0].end - relaxed[0].start > packed[0].end - packed[0].start


def test_regroups_required_stops_when_real_transfer_exceeds_daily_window():
    import asyncio
    from app.agents.planning import generate

    catalog = {key: {**places()["a"], "id": key, "name": key} for key in "abcd"}
    coordinates = {key: [120 + index * 0.01, 30] for index, key in enumerate(catalog)}
    locations = {key: {"coordinates": value} for key, value in coordinates.items()}
    trip = inputs(last="2027-04-04", choices={key: "required" for key in catalog})

    class Map:
        async def route(self, city, mode, date, departure, first, second):
            if first in (coordinates["a"], coordinates["b"]) and second in (coordinates["a"], coordinates["b"]):
                return {"minutes": 727, "distance": 12000} if mode == "walking" else None
            return {"minutes": 15, "distance": 1000}

    class AI:
        async def invoke(self, *args):
            from app.integrations.providers import ProviderError
            raise ProviderError("test uses the rules fallback")

    result, report = asyncio.run(generate(Map(), AI(), trip, catalog, {}, [], [], [], locations))
    assert result is None and report["status"] == "unverified"
    preview = [{item["id"] for item in row["activities"]} for row in report["preview_days"]]
    assert set.union(*preview) == set(catalog)
    assert all(not {"a", "b"}.issubset(stops) for stops in preview)
    assert codes(report) == {"opening_unknown"}


def test_automatic_recovery_can_move_required_stop_before_next_days_reservation():
    import asyncio
    from app.agents.planning import generate
    from app.integrations.providers import ProviderError

    catalog = {key: {**places()["a"], "id": key, "name": key, "minimum_stay": 180,
                     "suggested_stay": 180} for key in "ab"}
    catalog["c"] = {**places()["a"], "id": "c", "name": "c"}
    locations = {key: {"coordinates": [120 + index * 0.01, 30]} for index, key in enumerate(catalog)}
    trip = inputs(last="2027-04-04", choices={"a": "required", "b": "required"},
                  fixed=[{"date":"2027-04-04", "id":"c", "start":1020, "end":1080, "locked":True}])

    class Map:
        async def route(self, city, mode, date, departure, first, second):
            pair = [point[0] for point in (first, second)]
            return {"minutes": 247 if max(pair) < 120.02 else 20, "distance": 1000}

    class AI:
        async def invoke(self, *args):
            raise ProviderError("test uses the rules fallback")

    result, report = asyncio.run(generate(Map(), AI(), trip, catalog, {}, [], [], [], locations))
    assert result is None and report["generation_mode"] == "automatic_adjustment"
    first, second = report["preview_days"]
    assert len(first["activities"]) == 1
    moved, appointment = second["activities"]
    assert moved["id"] in {"a", "b"} and moved["end"] + 20 <= 1020
    assert (appointment["id"], appointment["start"], appointment["end"], appointment["locked"]) == ("c", 1020, 1080, True)
    assert codes(report) == {"opening_unknown"}


def test_route_recovery_uses_real_walking_and_marks_confirmation_warning():
    import asyncio
    from app.agents.planning import route_evidence

    class Map:
        def __init__(self):
            self.calls = []

        async def route(self, city, mode, date, departure, first, second):
            self.calls.append(mode)
            return {"source": "amap", "minutes": 25} if mode == "walking" else None

    trip = inputs(mode="transit")
    current = day(("a", 540, 600, False), ("b", 635, 695, False))
    coordinates = {"a": {"coordinates":[120,30]}, "b": {"coordinates":[121,31]}}
    amap = Map()
    routes = asyncio.run(route_evidence(amap, trip, [current], coordinates))
    assert amap.calls == ["transit", "transit", "walking"]
    report = validate(trip, [current], places(), evidence("a", "b"), routes, coordinates)
    assert report["status"] == "valid"
    assert codes(report) == {"route_alternative"}

def test_generation_reserves_daytime_for_large_attractions():
    from app.services.visit_profile import visit_profile

    for name, suggested in (("成都欢乐谷", 420), ("成都大熊猫繁育研究基地", 240),
                            ("青城山景区", 270), ("城市博物馆", 150)):
        place = {**places()["a"], "name": name}
        profile = visit_profile(place)
        assert profile["suggested_stay"] >= suggested
        start = 17 * 60
        plan = day(("a", start, start + profile["minimum_stay"], False))
        report = validate(inputs(), [plan], {"a": place}, evidence("a"), {}, {"a": {}}, generation=True)
        assert "day_visit" in codes(report)

def test_specific_visit_advice_and_independent_fallback():
    from app.rag.web import visit_advice
    from app.services.visit_profile import visit_profile, late_day_visit

    museum = dict(name="小型博物馆", category="博物馆", minimum_stay=75, suggested_stay=150)
    advice = visit_advice("建议游览时长：30-50分钟。推荐参观时段：下午。")
    profile = visit_profile(museum, {"visit_advice": advice})
    assert (profile["minimum_stay"], profile["suggested_stay"]) == (30, 40)
    assert late_day_visit(profile, inputs(), 600)
    assert not late_day_visit(profile, inputs(), 900)
    advice = visit_advice("推荐参观时间：09:00-11:30。营业时间：8小时。")
    profile = visit_profile(museum, {"visit_advice": advice})
    assert profile["suggested_stay"] == 150
    assert profile["start_window"] == (540, 690)

def test_meals_extend_long_visit_and_preserve_transfer_slack():
    from app.agents.planning import allow_meals_and_transfers
    trip = inputs()
    current = day(("a", 600, 830, False), ("b", 926, 986, False))
    catalog = {"a": {**places()["a"], "suggested_stay": 240}, "b": places()["b"]}
    routes = {"2027-04-03/a/b": {"minutes": 96}}
    result = allow_meals_and_transfers(trip, [current], catalog, routes, set(), [])
    first, second = result[0].activities
    assert first.end - first.start == 280
    assert second.start >= first.end + 96 + 10
