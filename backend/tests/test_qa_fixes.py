"""Fixes from the December QA pass: input checks, counts, deleted events, scheduled jobs, thumbnails."""
import io
import uuid
from datetime import timedelta

import pytest
from bson import ObjectId
from PIL import Image

from app.core.config import settings
from app.core.security import hash_password
from app.utils.dates import today_local, utcnow
from app.utils.phone import normalise_mobile, normalise_phone

API = "/api/v1"
TODAY = today_local()


def ok(r, code=200):
    assert r.status_code == code, f"{r.status_code}: {r.text}"
    return r.json()


def _village(client, admin):
    tag = uuid.uuid4().hex[:6]
    t = ok(client.post(f"{API}/talukas", headers=admin, json={"name": f"QA-T-{tag}", "district": "District Q"}), 201)
    return ok(client.post(f"{API}/villages", headers=admin, json={"name": f"QA-V-{tag}", "taluka_id": t["id"]}), 201)


# ---- mobile numbers ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, clean", [
    ("9876543210", "9876543210"), ("+91 98765 43210", "9876543210"), ("098765-43210", "9876543210"),
    ("919876543210", "9876543210"), ("", None), (None, None),
])
def test_mobile_is_cleaned(raw, clean):
    assert normalise_mobile(raw) == clean


@pytest.mark.parametrize("raw", ["12345", "5876543210", "98765432101", "abcdefghij"])
def test_bad_mobile_is_rejected(raw):
    with pytest.raises(ValueError):
        normalise_mobile(raw)


def test_landline_allowed_where_a_phone_is_accepted():
    assert normalise_phone("02452 220123") == "02452220123"


def test_girl_form_checks_mobile_class_and_birth_date(client, admin):
    v = _village(client, admin)
    base = {"name": f"Komal Jadhav {uuid.uuid4().hex[:5]}", "village_id": v["id"], "household": {"father_name": "Vilas Jadhav"}}

    bad_phone = client.post(f"{API}/girls", headers=admin, json={**base, "age": 14, "phone": "12345"})
    assert bad_phone.status_code == 422 and "10-digit" in bad_phone.text
    bad_class = client.post(f"{API}/girls", headers=admin, json={**base, "age": 14, "standard": "18"})
    assert bad_class.status_code == 422 and "1 to 12" in bad_class.text
    too_young = client.post(f"{API}/girls", headers=admin, json={**base, "dob": str(TODAY - timedelta(days=400))})
    assert too_young.status_code == 422 and "5 to 30" in too_young.text

    g = ok(client.post(f"{API}/girls", headers=admin, json={
        **base, "dob": str(TODAY.replace(year=TODAY.year - 14) - timedelta(days=3)), "standard": "8",
        "phone": "+91 98765 43210", "household": {"father_name": "Vilas Jadhav", "phone": "098765-11111"}}), 201)
    assert g["phone"] == "9876543210" and g["household"]["phone"] == "9876511111"

    # Saving the form again without touching the numbers keeps them.
    again = ok(client.patch(f"{API}/girls/{g['id']}", headers=admin, json={"standard": "9"}))
    assert again["phone"] == "9876543210" and again["household"]["phone"] == "9876511111"


# ---- users page counts ------------------------------------------------------------------------

def test_user_role_counts_cover_every_page_and_ignore_the_role_filter(client, admin, mongo):
    now = utcnow()
    tag = uuid.uuid4().hex[:6]
    mongo.users.insert_many([{
        "name": f"Count vol {tag} {i}", "phone": "6" + str(uuid.uuid4().int)[:9], "role": "volunteer",
        "password_hash": hash_password("pass12345"), "is_active": True, "created_at": now, "updated_at": now,
    } for i in range(3)])
    expected = mongo.users.count_documents({"role": "volunteer"})
    page = ok(client.get(f"{API}/users", headers=admin, params={"page_size": 1}))
    assert page["role_counts"]["volunteer"] == expected
    filtered = ok(client.get(f"{API}/users", headers=admin, params={"role": "super_admin", "page_size": 1}))
    assert filtered["role_counts"]["volunteer"] == expected


# ---- deleted events ---------------------------------------------------------------------------

def test_deleted_events_are_not_counted_as_cancelled(client, admin):
    v = _village(client, admin)
    ev = ok(client.post(f"{API}/events", headers=admin, json={
        "title": f"Deleted camp {uuid.uuid4().hex[:5]}", "event_type": "health_camp", "village_id": v["id"],
        "event_date": str(TODAY + timedelta(days=2))}), 201)
    window = {"start_date": str(TODAY), "end_date": str(TODAY + timedelta(days=5)), "group_by": "village"}
    before = ok(client.get(f"{API}/events/planned-vs-conducted", headers=admin, params=window))["totals"]
    assert client.delete(f"{API}/events/{ev['id']}", headers=admin, params={"reason": "Created by mistake"}).status_code in (200, 204)

    cancelled = ok(client.get(f"{API}/events", headers=admin, params={"status": "cancelled", "page_size": 200}))
    assert ev["id"] not in {e["id"] for e in cancelled["items"]}
    after = ok(client.get(f"{API}/events/planned-vs-conducted", headers=admin, params=window))["totals"]
    assert after["planned"] == before["planned"] - 1


def test_event_list_shows_village_and_newest_first(client, admin):
    v = _village(client, admin)
    for days in (1, 3):
        ok(client.post(f"{API}/events", headers=admin, json={
            "title": f"Order check {days}", "event_type": "health_camp", "village_id": v["id"],
            "event_date": str(TODAY + timedelta(days=days))}), 201)
    items = ok(client.get(f"{API}/events", headers=admin, params={"village_id": v["id"]}))["items"]
    assert [e["title"] for e in items] == ["Order check 3", "Order check 1"]
    assert items[0]["village"]["name"] == v["name"]


# ---- volunteer history ------------------------------------------------------------------------

def test_volunteer_history_leaves_out_planned_events(client, admin, mongo):
    v = _village(client, admin)
    now = utcnow()
    vid = mongo.users.insert_one({
        "name": "History Tai", "phone": "8" + str(uuid.uuid4().int)[:9], "role": "volunteer", "is_active": True,
        "password_hash": hash_password("pass12345"), "village_ids": [ObjectId(v["id"])], "village_id": ObjectId(v["id"]),
        "created_at": now, "updated_at": now,
    }).inserted_id
    for title, days in (("Past meeting", -2), ("Next week meeting", 7)):
        start = now + timedelta(days=days)
        mongo.events.insert_one({"title": title, "status": "planned", "start_at": start, "end_at": start,
                                 "village_id": ObjectId(v["id"]), "responsible_volunteer_id": vid,
                                 "attendance": [], "is_deleted": False})
    feed = ok(client.get(f"{API}/volunteers/{vid}/history", headers=admin))
    titles = [i["summary"] for i in feed if i["type"] == "event"]
    assert any("Past meeting" in s for s in titles) and not any("Next week" in s for s in titles)


# ---- scheduled jobs on serverless -------------------------------------------------------------

def test_cron_endpoint_needs_the_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", "")
    assert client.post(f"{API}/internal/run-jobs").status_code == 503

    monkeypatch.setattr(settings, "cron_secret", "s3cret-for-tests")
    assert client.post(f"{API}/internal/run-jobs").status_code == 401
    assert client.post(f"{API}/internal/run-jobs", headers={"Authorization": "Bearer wrong"}).status_code == 401

    calls = []

    async def fake_run(db):
        calls.append(db)
        return {"alerts": 0}

    monkeypatch.setattr("app.api.routes.internal.run_jobs_once", fake_run)
    r = ok(client.get(f"{API}/internal/run-jobs", headers={"Authorization": "Bearer s3cret-for-tests"}))
    assert r["ok"] and r["result"] == {"alerts": 0} and len(calls) == 1


def test_service_status_lists_ai_and_jobs(client, admin):
    services = {s["service"]: s for s in ok(client.get(f"{API}/config/providers/status", headers=admin))}
    assert {"ai_assistant", "sms", "email", "push", "scheduled_jobs"} <= set(services)


# ---- thumbnails -------------------------------------------------------------------------------

def _png(size=(1600, 1200)):
    buf = io.BytesIO()
    Image.new("RGB", size, (200, 80, 40)).save(buf, "PNG")
    return buf.getvalue()


def test_photo_thumbnail_is_small_and_cached(client, admin, mongo):
    now = utcnow()
    event_id = str(mongo.events.insert_one({
        "title": "Thumb test", "status": "planned", "event_date": now, "start_at": now, "end_at": now,
        "attendance": [], "media_ids": [], "is_deleted": False}).inserted_id)
    big = _png()
    media = ok(client.post(f"{API}/media", headers=admin, files={"file": ("camp.png", big, "image/png")},
                           data={"entity_type": "event", "entity_id": event_id}), 201)

    r = client.get(f"{API}/media/{media['id']}/thumb", headers=admin)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    img = Image.open(io.BytesIO(r.content))
    assert max(img.size) <= 480 and len(r.content) < len(big)
    assert mongo.media.find_one({"_id": ObjectId(media["id"])}).get("thumb_gridfs_id")
    # Second request is served from the stored copy.
    assert client.get(f"{API}/media/{media['id']}/thumb", headers=admin).content == r.content

    pdf = ok(client.post(f"{API}/media", headers=admin, files={"file": ("plan.pdf", b"%PDF-1.4 test", "application/pdf")},
                         data={"entity_type": "event", "entity_id": event_id}), 201)
    assert client.get(f"{API}/media/{pdf['id']}/thumb", headers=admin).status_code == 404

    assert client.delete(f"{API}/media/{media['id']}", headers=admin, params={"reason": "test cleanup"}).status_code == 204

