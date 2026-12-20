import json
from pathlib import Path
import pytest

from tripwise_fixtures import inputs
from app.services.candidates import prepare, street_experience
from app.services.constraints import validate
from app.services.visit_profile import visit_profile, late_day_visit
from app.schemas import Day, Activity
from datetime import timedelta


def sample():
    return json.loads((Path(__file__).parent / "fixtures/chunxi_pois.json").read_text("utf-8-sig"))


@pytest.mark.parametrize("reverse", [False, True])
def test_actual_chunxi_variants_are_one_walk_and_internet_cafe_is_excluded(reverse):
    data = sample()
    places = dict(reversed(list(data["places"].items()))) if reverse else data["places"]
    # Drop earlier, incorrect group metadata to verify classification from original POI data.
    for hit in data["locations"].values():
        for field in ("group_id", "area_id", "experience_id"):
            hit.pop(field, None)
    result, excluded = prepare(places, data["locations"], inputs())
    assert len(result) == 1  # Ordinary restaurants are supporting options, not automatic core visits.
    walk = [key for key, place in result.items() if street_experience(place, data["locations"][key])]
    assert len(walk) == 1
    assert any("拂晓" in places[item["place_id"]]["name"] for item in excluded)
    assert not any("网咖" in place["name"] for place in result.values())
    identities = {key: place["experience_id"] for key, place in result.items()}
    again, _ = prepare(result, data["locations"], inputs())
    assert {key: place["experience_id"] for key, place in again.items()} == identities
    assert next(place for key, place in result.items() if key in walk)["included_experiences"]


@pytest.mark.parametrize("different_days", [False, True])
def test_final_validator_rejects_actual_repeated_streets_without_trusting_group_labels(different_days):
    data = sample()
    ids = [key for key, place in data["places"].items()
           if place["name"] in ("春熙路步行街", "春熙路-太古里商圈")]
    assert len(ids) == 2
    trip = inputs(last=inputs().first+timedelta(days=int(different_days)))
    if different_days:
        days = [Day(date=trip.first,activities=[Activity(id=ids[0],start=600,end=660)]),
                Day(date=trip.last,activities=[Activity(id=ids[1],start=600,end=660)])]
    else:
        days = [Day(date=trip.first,activities=[Activity(id=ids[0],start=600,end=660),
                                               Activity(id=ids[1],start=780,end=840)])]
    for hit in data["locations"].values():
        hit["group_id"] = hit["poi_id"]
        hit.pop("experience_id", None)
    report = validate(trip, days, data["places"], {}, {}, data["locations"], generation=True)
    assert any(issue["code"] == "experience_duplicate" for issue in report["issues"])


def test_night_market_default_is_evening_but_explicit_web_advice_has_priority():
    place = dict(name="春熙路夜市",category="餐饮服务",minimum_stay=30,suggested_stay=60)
    profile = visit_profile(place)
    assert late_day_visit(profile, inputs(), 11*60)
    assert not late_day_visit(profile, inputs(), 19*60)
    sourced = visit_profile(place, {"visit_advice":{"start_window":[960,1200]}})
    assert not late_day_visit(sourced, inputs(), 17*60)


def test_selected_street_variants_do_not_imply_requested_revisit():
    data = sample()
    ids = [key for key, place in data["places"].items()
           if place["name"] in ("春熙路步行街", "春熙路-太古里商圈")]
    trip = inputs(last=inputs().first+timedelta(days=1), choices={key:"preferred" for key in ids})
    days = [Day(date=day, activities=[Activity(id=key,start=600,end=660)])
            for day, key in zip(trip.dates, ids)]
    report = validate(trip, days, data["places"], {}, {}, data["locations"], generation=True)
    assert any(issue["code"] == "experience_duplicate" for issue in report["issues"])


def test_nearby_independent_museum_is_not_merged_into_street_experience():
    data = sample()
    records, hits = data["places"], data["locations"]
    records["museum"] = dict(id="museum",name="独立博物馆",city="成都",category="博物馆",
                              aliases=[],map_poi="museum",minimum_stay=60,suggested_stay=120)
    hits["museum"] = dict(poi_id="museum",name="独立博物馆",coordinates=[104.0789,30.6548],
                          poi_type="科教文化服务;博物馆",address="附近路1号")
    result, _ = prepare(records, hits, inputs())
    assert "museum" in result
    assert result["museum"]["experience_id"] != next(place["experience_id"] for key,place in result.items()
            if street_experience(place,hits[key]))
