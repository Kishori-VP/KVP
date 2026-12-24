"""External calls for admins only, girl timeline, weekly activity report, drill-down report, gat names."""

import io
from datetime import UTC, date, datetime, timedelta

import pytest
from openpyxl import load_workbook

from app.services.report_delivery import next_run_after
from app.utils.dates import local_tz

API = "/api/v1"
X: dict = {}
TODAY = datetime.now(local_tz()).date()
PERIOD = {"period": "custom", "start_date": str(TODAY - timedelta(days=7)), "end_date": str(TODAY)}


@pytest.fixture(scope="module", autouse=True)
def _leave_no_trace(client, mongo):
    """The test files share one database, and later ones check exact counts: put it back as it was."""
    before = {name: list(mongo[name].find()) for name in mongo.list_collection_names()}
    yield
    for name in mongo.list_collection_names():
        mongo[name].delete_many({})
        if before.get(name):
            mongo[name].insert_many(before[name])


def ok(r, code=200):
    assert r.status_code == code, f"{r.status_code}: {r.text}"
    return r.json()


def login(client, phone, password):
    out = ok(client.post(f"{API}/auth/login", json={"identifier": phone, "password": password}))
    return {"Authorization": f"Bearer {out['access_token']}"}


def test_setup(client, admin):
    t = ok(client.post(f"{API}/talukas", headers=admin, json={"name": "Drill taluka", "district": "Parbhani"}), 201)
    v = ok(client.post(f"{API}/villages", headers=admin, json={"name": "Drillgaon", "taluka_id": t["id"]}), 201)
    v2 = ok(client.post(f"{API}/villages", headers=admin, json={"name": "Quietgaon", "taluka_id": t["id"]}), 201)
    kishori = ok(client.post(f"{API}/groups", headers=admin, json={"name": "जिजाऊ", "village_id": v["id"]}), 201)
    bal = ok(client.post(f"{API}/groups", headers=admin, json={
        "name": "संभाजी", "village_id": v["id"], "group_type": "bal_panchayat"}), 201)
    ok(client.post(f"{API}/users", headers=admin, json={
        "name": "Drill volunteer", "phone": "9847120365", "password": "volunteer-drill", "role": "volunteer",
        "village_id": v["id"]}), 201)
    ok(client.post(f"{API}/users", headers=admin, json={
        "name": "Drill admin", "phone": "9844444444", "password": "admin1-drill", "role": "admin_1"}), 201)
    X.update(taluka=t["id"], village=v["id"], quiet=v2["id"], kishori=kishori["id"], bal=bal["id"],
             vol=login(client, "9847120365", "volunteer-drill"), admin1=login(client, "9844444444", "admin1-drill"))
    girl = {"village_id": v["id"], "age": 15, "confirm_not_duplicate": True}
    X["girl"] = ok(client.post(f"{API}/girls", headers=X["vol"], json={**girl, "name": "Asha", "group_id": kishori["id"]}), 201)["id"]
    X["loose"] = ok(client.post(f"{API}/girls", headers=X["vol"], json={**girl, "name": "Bina"}), 201)["id"]


def test_external_calls_are_for_admins_only(client, admin):
    girl = ok(client.post(f"{API}/external-girls", headers=X["admin1"], json={"name": "Town girl", "phone": "9855555555"}), 201)
    call = ok(client.post(f"{API}/external-calls", headers=X["admin1"], json={
        "external_girl_id": girl["id"], "call_date": str(TODAY), "purpose": "routine"}), 201)
    ok(client.get(f"{API}/external-calls", headers=X["admin1"]))
    vol = X["vol"]
    for r in (client.get(f"{API}/external-girls", headers=vol), client.get(f"{API}/external-girls/{girl['id']}", headers=vol),
              client.post(f"{API}/external-girls", headers=vol, json={"name": "No", "phone": "9866666666"}),
              client.get(f"{API}/external-calls", headers=vol), client.get(f"{API}/external-calls/{call['id']}", headers=vol),
              client.patch(f"{API}/external-calls/{call['id']}", headers=vol, json={"notes": "x"}),
              client.post(f"{API}/external-calls", headers=vol, json={
                  "external_girl_id": girl["id"], "call_date": str(TODAY), "purpose": "routine"})):
        assert r.status_code == 403, r.text


def _records(mongo):
    from bson import ObjectId as O
    start = datetime.combine(TODAY - timedelta(days=2), datetime.min.time(), tzinfo=local_tz()).replace(hour=10)
    day = datetime.combine(TODAY - timedelta(days=2), datetime.min.time()).replace(tzinfo=UTC)
    base = {"village_id": O(X["village"]), "end_at": start + timedelta(hours=1), "start_at": start, "status": "completed",
            "approval": {"status": "approved"}, "planned": True}
    child = O()
    mongo.groups.update_one({"_id": O(X["bal"])}, {"$set": {"members": [
        {"_id": child, "name": "Raju", "gender": "boy"}, {"_id": O(), "name": "Quiet boy", "gender": "boy"}]}})
    mongo.events.insert_many([
        {**base, "title": "Monthly meet", "event_type": "kishori_meeting", "group_ids": [O(X["kishori"])],
         "attendance": [{"girl_id": O(X["girl"]), "group_id": O(X["kishori"]), "present": True}]},
        # No gat chosen on the event: the gat comes from who was present.
        {**base, "title": "Camp day", "event_type": "health_camp", "group_ids": [],
         "attendance": [{"girl_id": O(X["girl"]), "group_id": O(X["kishori"]), "present": True},
                        {"girl_id": O(X["loose"]), "group_id": None, "present": False}],
         "child_attendance": [{"member_id": str(child), "group_id": O(X["bal"]), "name": "Raju", "gender": "boy", "present": True}]},
        {**base, "title": "Still planned", "event_type": "other", "status": "scheduled", "group_ids": [], "attendance": []}])
    vol_id = mongo.users.find_one({"phone": "9847120365"})["_id"]
    mongo.home_visits.insert_one({"village_id": O(X["village"]), "volunteer_id": vol_id, "visit_date": day, "status": "completed",
                                  "purpose": "routine", "girl_ids": [O(X["girl"])], "approval": {"status": "approved"}})
    mongo.activity_reports.insert_one({
        "village_id": O(X["village"]), "volunteer_id": vol_id, "report_date": day, "approval": {"status": "approved"},
        "activities": ["kishori_group_meeting", "home_visit", "other_work"], "group_ids": [O(X["kishori"])],
        "girls_present": 9, "home_visits_count": 1, "home_visit_girl_ids": [O(X["girl"])]})


def test_weekly_activity_report(client, admin, mongo):
    _records(mongo)
    rep = ok(client.get(f"{API}/reports/weekly_activity", headers=admin, params={**PERIOD, "taluka_id": X["taluka"]}))
    [section] = rep["sections"]
    assert [c["label"] for c in section["columns"]] == ["Village Name", "Date", "Activities conducted"]
    [row] = section["rows"]
    assert row["village"] == "Drillgaon" and row["date"] == str(TODAY - timedelta(days=2))
    parts = row["activities"].split("; ")
    # The daily report's meeting and visit are the same work as the event and the visit record.
    assert parts == ["Kishori group meeting: Monthly meet [जिजाऊ] – 1 girl",
                     "Health camp: Camp day [जिजाऊ, संभाजी (Bal Panchayat)] – 1 girl, 1 boy",
                     "Other work", "Home visits: 1 (1 girl)"]
    assert rep["notes"] == ["No activity recorded in: Quietgaon."]


def test_drill_down_report(client, admin):
    rep = ok(client.get(f"{API}/reports/drill_down", headers=admin, params={**PERIOD, "taluka_id": X["taluka"]}))
    assert [s["title"] for s in rep["sections"]] == ["Talukas", "Villages"]  # members come in the tree only
    [taluka] = rep["tree"]
    assert taluka["name"] == "Drill taluka" and [v["name"] for v in taluka["villages"]] == ["Drillgaon", "Quietgaon"]
    village = taluka["villages"][0]
    assert (village["girls"], village["boys"], village["gats_count"]) == (2, 2, 2)
    gats = {g["name"]: g for g in village["gats"]}
    assert [g["type"] for g in village["gats"]] == ["kishori", "bal_panchayat", None]
    asha = gats["जिजाऊ"]["members"][0]
    assert (asha["name"], asha["girl_id"], asha["events"], asha["visits"]) == ("Asha", X["girl"], 2, 1)
    assert sorted(a["text"] for a in asha["activities"]) == ["Camp day", "Home visit", "Monthly meet"]
    raju, quiet = gats["संभाजी"]["members"]
    assert raju["gender"] == "boy" and [a["text"] for a in raju["activities"]] == ["Camp day"]
    assert quiet["activities"] == []
    assert [m["name"] for m in gats["Not in any gat"]["members"]] == ["Bina"]

    params = {**PERIOD, "taluka_id": X["taluka"]}
    book = load_workbook(io.BytesIO(client.get(f"{API}/reports/drill_down", headers=admin, params={**params, "format": "xlsx"}).content))
    assert book.sheetnames == ["Summary", "Talukas", "Villages", "Drill-down"]
    sheet = book["Drill-down"]
    levels = {sheet.cell(r, 4).value: sheet.row_dimensions[r].outlineLevel for r in range(2, sheet.max_row + 1)}
    assert levels["Asha"] == 3 and levels["    Camp day"] == 4
    csv = client.get(f"{API}/reports/drill_down", headers=admin, params={**params, "format": "csv"}).content.decode("utf-8-sig")
    assert "Drill taluka,Drillgaon,संभाजी,Bal Panchayat,Raju,Boy,1,0," in csv
    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK")):
        assert client.get(f"{API}/reports/drill_down", headers=admin, params={**params, "format": fmt}).content.startswith(magic)


def test_gat_names_in_event_reports(client, admin, mongo):
    rep = ok(client.get(f"{API}/reports/event_completion", headers=admin, params={**PERIOD, "taluka_id": X["taluka"]}))
    [section] = rep["sections"]
    assert "Gat" in [c["label"] for c in section["columns"]]
    assert {r["title"]: r["gat"] for r in section["rows"]} == {
        "Monthly meet": "जिजाऊ", "Camp day": "जिजाऊ, संभाजी (Bal Panchayat)", "Still planned": None}
    ev = mongo.events.find_one({"title": "Monthly meet"})
    book = load_workbook(io.BytesIO(client.get(f"{API}/events/{ev['_id']}/export", headers=admin, params={"format": "xlsx"}).content))
    assert ["Gat", "जिजाऊ"] in [[c.value for c in row[:2]] for row in book["Summary"].iter_rows()]


def test_girl_timeline(client, admin):
    for who in (admin, X["admin1"], X["vol"]):
        out = ok(client.get(f"{API}/girls/{X['girl']}/participation", headers=who))
        assert out["counts"] == {"events": 1, "camps": 1, "home_visits": 1, "health_checks": 0}
        camp = next(i for i in out["items"] if i.get("is_camp"))
        assert camp["event_type_label"] == "Health camp" and camp["village_name"] == "Drillgaon"
        assert camp["gat_names"] == "जिजाऊ"  # her own gat, not everyone else's
        assert next(i for i in out["items"] if i["type"] == "home_visit")["volunteer_name"] == "Drill volunteer"


def test_group_list_counts_boys_and_girls(client, admin):
    groups = {g["name"]: g for g in ok(client.get(f"{API}/groups", headers=X["admin1"], params={
        "village_id": X["village"], "with_counts": True}))["items"]}
    assert (groups["जिजाऊ"]["girls_count"], groups["जिजाऊ"]["boys_count"]) == (1, 0)
    assert (groups["संभाजी"]["girls_count"], groups["संभाजी"]["boys_count"]) == (0, 2)


def test_built_in_monday_schedule(client, admin):
    [sch] = [s for s in ok(client.get(f"{API}/reports/schedules", headers=admin)) if s.get("system_key") == "weekly_activity"]
    assert sch["is_active"] and sch["frequency"] == "weekly" and sch["all_super_admins"]
    nxt = next_run_after("weekly", TODAY).astimezone(local_tz())
    assert nxt.weekday() == 0 and nxt.hour == 7 and nxt.date() > TODAY
    out = ok(client.post(f"{API}/reports/schedules/{sch['id']}/run-now", headers=admin))
    start, end = (date.fromisoformat(out["period"][k][:10]) for k in ("start", "end"))
    assert start.weekday() == 0 and (end - start).days == 6 and end < TODAY  # the whole week before
    assert {f["format"] for f in out["files"]} == {"pdf", "xlsx"} and len(out["recipient_user_ids"]) >= 1


def test_deleted_monday_schedule_does_not_come_back(client, admin, mongo):
    import asyncio

    from pymongo import AsyncMongoClient

    from app.core.config import settings
    from app.seed.defaults import ensure_weekly_activity_schedule

    sch = mongo.report_schedules.find_one({"system_key": "weekly_activity"})
    assert client.delete(f"{API}/reports/schedules/{sch['_id']}", headers=admin).status_code == 204

    async def restart():
        conn = AsyncMongoClient(settings.mongodb_uri)
        await ensure_weekly_activity_schedule(conn[settings.mongodb_db_name])
        await conn.close()

    asyncio.run(restart())
    assert [s for s in ok(client.get(f"{API}/reports/schedules", headers=admin)) if s.get("system_key")] == []
    assert mongo.report_schedules.count_documents({"is_active": True, "system_key": "weekly_activity"}) == 0
