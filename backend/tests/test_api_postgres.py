"""Opt in with TRIPWISE_TEST_DATABASE_URL pointing to a migrated disposable database."""
from datetime import date
import os
from uuid import uuid4

import pytest

if not os.getenv("TRIPWISE_TEST_DATABASE_URL"):
    pytest.skip("no PostgreSQL integration database configured", allow_module_level=True)

os.environ["DATABASE_URL"] = os.environ["TRIPWISE_TEST_DATABASE_URL"]

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Knowledge, Place, User
from app.rag.local import index_document, model, retrieve
from app.repositories.db import SessionLocal


def register(client, prefix):
    result = client.post("/api/auth/register", json={
        "email": f"{prefix}-{uuid4().hex}@example.test", "nickname": prefix, "password": "a-test-password"})
    assert result.status_code == 201, result.text
    return result.json()["id"]


def test_auth_owner_and_admin_boundaries():
    with TestClient(app) as alice, TestClient(app) as bob:
        assert alice.get("/api/trips").status_code == 401
        register(alice, "alice")
        bob_id = register(bob, "bob")
        trip = alice.post("/api/trips", json={
            "name": "周末", "city": "杭州", "first": "2027-04-03", "last": "2027-04-03"})
        assert trip.status_code == 201, trip.text
        path = "/api/trips/" + trip.json()["id"]
        assert alice.get(path).status_code == 200
        assert bob.get(path).status_code == 404
        assert bob.delete(path).status_code == 404
        assert bob.get("/api/admin").status_code == 403
        with SessionLocal.begin() as db:
            db.get(User, bob_id).admin = True
        assert bob.get("/api/admin").status_code == 200
        assert bob.get(path).status_code == 404
        assert alice.delete(path).status_code == 204
        assert alice.post("/api/auth/logout").status_code == 204
        assert alice.get("/api/trips").status_code == 401


def test_draft_edit_confirm_isolated_snapshots_and_revision_conflicts():
    key = "verification-" + uuid4().hex
    with SessionLocal.begin() as db:
        db.add(Place(id=key, city="杭州", category="测试", name="模拟行程测试地点", suggested_stay=60))
        db.flush()
        when = date(2027, 4, 3)
        db.add(Knowledge(place_id=key, title="测试资料", content="验证结构化开放证据",
                         source="https://example.test/test", version=1, verified=True,
                         valid_from=when, valid_to=when, facts={"hours":{"5":[{"start":540,"end":1080}]},
                                                             "closed_dates":[], "booking_required":True}))

    async def mock_location(place):
        return {"poi_id":"sample-from-mock", "coordinates":[120,30], "source":"amap", "freshness":"online"}

    with TestClient(app) as client:
        register(client, "draft")
        app.state.amap.locate = mock_location
        response = client.post("/api/trips", json={
            "name":"验证草稿","city":"杭州","first":"2027-04-03","last":"2027-04-03",
            "choices":{key:"required"}})
        assert response.status_code == 201, response.text
        trip = response.json()
        path = "/api/trips/" + trip["id"]
        days = [{"date":"2027-04-03","activities":[{"id":key,"start":540,"end":600}]}]
        first = client.put(path+"/draft", json={"revision":0,"input_revision":1,"days":days})
        assert first.status_code == 200, first.text
        warnings = [issue["key"] for issue in first.json()["report"]["issues"] if issue["severity"] == "warning"]
        confirmation = dict(revision=1, input_revision=1, key="first-confirm",
                            report_digest=first.json()["report"]["digest"], acknowledged=[])
        assert client.post(path+"/confirm", json=confirmation).status_code == 409
        confirmation["acknowledged"] = warnings
        formal = client.post(path+"/confirm", json=confirmation)
        assert formal.status_code == 200, formal.text
        assert client.post(path+"/confirm", json=confirmation).json() == formal.json()
        days[0]["activities"][0].update(start=600, end=660)
        assert client.put(path+"/draft", json={"revision":0,"input_revision":1,"days":days}).status_code == 409
        result = client.put(path+"/draft", json={"revision":1,"input_revision":1,"days":days})
        assert result.status_code == 200 and result.json()["revision"] == 2
        confirmation.update(revision=2, key="second-confirm", report_digest=result.json()["report"]["digest"])
        assert client.post(path+"/confirm", json=confirmation).status_code == 409
        trip = client.get(path).json()
        assert trip["formal"]["days"][0]["activities"][0]["start"] == 540
        assert trip["draft"]["days"][0]["activities"][0]["start"] == 600
        confirmation["replace"] = True
        result = client.post(path+"/confirm", json=confirmation)
        assert result.status_code == 200 and result.json()["revision"] == 2
        assert client.delete(path).status_code == 204


def test_real_bge_vectors_rank_different_interests():
    try:
        model()
    except (ImportError, OSError):
        pytest.skip("BGE model unavailable in the local cache")
    category = "RAG test " + uuid4().hex[:10]
    with SessionLocal.begin() as db:
        for name, content in (
            ("西湖", "自然风光。湖畔观鸟、水域、荷花、湿地、看日落和山水景观。"),
            ("博物馆", "历史文化。博物馆参观、青铜器、书法、古代文物和历史展览。"),
        ):
            key = uuid4().hex
            db.add(Place(id=key, city="杭州", category=category, name=name, suggested_stay=60))
            db.flush()
            doc = Knowledge(place_id=key, title=name, content=content, source="synthetic-test-fixture", version=1)
            db.add(doc)
            db.flush()
            index_document(db, doc)
        names = {key: name for key, name in db.execute(select(Place.id,Place.name).where(Place.category==category))}
        bird = retrieve(db, "杭州", "想去自然湿地观鸟，欣赏湖泊和荷花", category=category, limit=1)
        museum = retrieve(db, "杭州", "参观历史文化展览，想看青铜器和博物馆", category=category, limit=1)
        assert names[bird[0]["place_id"]] == "西湖"
        assert names[museum[0]["place_id"]] == "博物馆"
        db.rollback()



@pytest.mark.parametrize("verified, expected", [(True, "completed"), (False, "preview")])
def test_job_repairs_candidate_and_separates_verified_drafts_from_previews(monkeypatch, verified, expected):
    from time import monotonic, sleep

    from app.api import trips
    from app.integrations.providers import ProviderError

    city = "规划测试" + uuid4().hex[:8]
    key = "planning-" + uuid4().hex
    when = date(2027, 4, 3)
    with SessionLocal.begin() as db:
        db.add(Place(id=key, city=city, category="历史文化", name="模拟地点", suggested_stay=60))
        db.flush()
        db.add(Knowledge(place_id=key, title="模型测试资料", content="验证规划任务使用的输入资料",
                         source="https://example.test/planning", version=1, verified=verified,
                         valid_from=when, valid_to=when, facts={"hours":{"5":[{"start":540,"end":1080}]},
                                                             "closed_dates":[], "booking_required":False}))

    calls = []

    async def mocked_model(purpose, prompt, data, **kwargs):
        calls.append(purpose)
        return {"days":[{"date":str(when),"theme":"历史文化探索","main_area":"城区","activities":[
            {"id":key,"name":"模拟地点","city":city,"activity_type":"sightseeing",
             "suggested_start":540,"suggested_end":780,"preferred_duration_minutes":240,"minimum_duration_minutes":60},
            {"name":"午餐","activity_type":"meal","suggested_start":780,"suggested_end":820,
             "preferred_duration_minutes":40,"minimum_duration_minutes":30}]}]}

    async def resolve(amap, inputs, item, specified):
        return specified[key], {"poi_id":"mock", "name":"模拟地点", "coordinates":[120,30], "source":"amap", "poi_type":"风景名胜"}

    async def no_network(*args, **kwargs):
        return [], None
    monkeypatch.setattr(trips.web, "search", no_network)
    monkeypatch.setattr(trips, "resolve_proposed_place", resolve)
    with TestClient(app) as client:
        register(client, "planning")
        app.state.ai.invoke = mocked_model
        result = client.post("/api/trips", json={
            "name":"规划测试","city":city,"first":str(when),"last":str(when),"style":"relaxed","choices":{key:"required"}})
        assert result.status_code == 201, result.text
        path = "/api/trips/" + result.json()["id"]
        request = {"revision":0,"input_revision":1}
        job = client.post(path+"/generate", json=request)
        assert job.status_code == 202, job.text
        job_path = path+"/jobs/"+job.json()["id"]
        deadline = monotonic() + 5
        while (status := client.get(job_path).json())["status"] in ("queued","planning","guide") and monotonic() < deadline:
            sleep(.05)
        assert status["status"] == expected, status
        draft = client.get(path).json()["draft"]
        if verified:
            assert calls == ["initial_plan"]
            assert draft["report"]["status"] == "valid"
            assert draft["days"][0]["activities"][0]["id"] == key
            assert draft["guide"] is None
        else:
            assert calls == ["initial_plan"]
            assert draft is None
            preview = status["result"]["preview"]
            assert preview["days"][0]["activities"][0]["id"] == key
            assert preview["report"]["status"] == "unverified"
            assert {issue["code"] for issue in preview["report"]["issues"]} == {"opening_unknown"}
        assert client.delete(path).status_code == 204
