"""The server, not the browser, keeps a volunteer to the girls of her own villages.

Covers every /girls endpoint a volunteer can call, against a girl in a village she is not
assigned to, plus the duplicate checker (which must not reveal other villages' girls even
when an admin removes village_id from the duplicate-matching fields).
"""
import uuid

from bson import ObjectId

from app.core.security import hash_password
from app.utils.dates import today_local, utcnow

API = "/api/v1"


def ok(r, code=200):
    assert r.status_code == code, f"{r.status_code}: {r.text}"
    return r.json()


def _volunteer(client, mongo, village_ids):
    phone = "7" + str(uuid.uuid4().int)[:9]
    now = utcnow()
    mongo.users.insert_one({
        "name": "Scoped volunteer", "phone": phone, "password_hash": hash_password("pass12345"), "role": "volunteer",
        "is_active": True, "village_ids": village_ids, "village_id": village_ids[0],
        "created_at": now, "updated_at": now,
    })
    r = ok(client.post(f"{API}/auth/login", json={"identifier": phone, "password": "pass12345"}))
    return {"Authorization": f"Bearer {r['access_token']}"}


def _setup(client, admin):
    tag = uuid.uuid4().hex[:6]
    t = ok(client.post(f"{API}/talukas", headers=admin, json={"name": f"GA-T-{tag}", "district": "District G"}), 201)
    own = ok(client.post(f"{API}/villages", headers=admin, json={"name": f"GA-Own-{tag}", "taluka_id": t["id"]}), 201)
    other = ok(client.post(f"{API}/villages", headers=admin, json={"name": f"GA-Other-{tag}", "taluka_id": t["id"]}), 201)
    household = {"father_name": f"Ramesh Kale {tag}"}
    mine = ok(client.post(f"{API}/girls", headers=admin, json={
        "name": f"Pooja Kale {tag}", "age": 14, "village_id": own["id"], "household": household}), 201)
    theirs = ok(client.post(f"{API}/girls", headers=admin, json={
        "name": f"Sunita Kale {tag}", "age": 14, "village_id": other["id"], "household": household}), 201)
    return tag, own, other, mine, theirs


def test_volunteer_cannot_reach_other_village_girls(client, mongo, admin):
    tag, own, other, mine, theirs = _setup(client, admin)
    vol = _volunteer(client, mongo, [ObjectId(own["id"])])

    # List: no filter, a filter for the other village, a search for her name, a taluka filter.
    for params in ({}, {"village_id": other["id"]}, {"q": theirs["name"]}, {"taluka_id": other["taluka_id"]}):
        ids = {g["id"] for g in ok(client.get(f"{API}/girls", headers=vol, params={"page_size": 500, **params}))["items"]}
        assert theirs["id"] not in ids, params

    # Every per-girl read and write endpoint answers 404, as if the girl does not exist.
    gid = theirs["id"]
    assert client.get(f"{API}/girls/{gid}", headers=vol).status_code == 404
    assert client.get(f"{API}/girls/{gid}/participation", headers=vol).status_code == 404
    assert client.get(f"{API}/girls/{gid}/health", headers=vol).status_code == 404
    assert client.get(f"{API}/girls/{gid}/cases", headers=vol).status_code == 404
    assert client.patch(f"{API}/girls/{gid}", headers=vol, json={"name": "Changed"}).status_code == 404
    assert client.post(f"{API}/girls/{gid}/health", headers=vol,
                       json={"recorded_on": str(today_local()), "hb_level": 11.5}).status_code == 404
    assert client.post(f"{API}/girls/{gid}/transfer-to-external", headers=vol,
                       json={"reason": "Moved away"}).status_code == 404
    # A village id passed where a girl id belongs is not a way in either.
    assert client.get(f"{API}/girls/{other['id']}", headers=vol).status_code == 404

    # Admin-only endpoints refuse a volunteer outright.
    assert client.get(f"{API}/girls/duplicates", headers=vol, params={"village_id": other["id"]}).status_code == 403
    assert client.delete(f"{API}/girls/{gid}", headers=vol).status_code == 403
    assert client.post(f"{API}/girls/{mine['id']}/merge", headers=vol,
                       json={"duplicate_id": gid, "reason": "same girl"}).status_code == 403

    # Writes cannot put a girl into, or move one into, the other village.
    assert client.post(f"{API}/girls", headers=vol, json={
        "name": f"New {tag}", "age": 12, "village_id": other["id"]}).status_code == 403
    assert client.patch(f"{API}/girls/{mine['id']}", headers=vol, json={"village_id": other["id"]}).status_code == 403
    assert client.post(f"{API}/girls/check-duplicates", headers=vol,
                       json={"name": theirs["name"], "village_id": other["id"]}).status_code == 403

    # Her own girl still works, so the checks above are not just a broken endpoint.
    assert ok(client.get(f"{API}/girls/{mine['id']}", headers=vol))["id"] == mine["id"]
    ok(client.get(f"{API}/girls/{mine['id']}/health", headers=vol))

    # Nothing about the other village's girl changed.
    after = ok(client.get(f"{API}/girls/{gid}", headers=admin))
    assert after["name"] == theirs["name"] and after["village_id"] == other["id"]


def test_duplicate_check_never_shows_other_villages(client, mongo, admin):
    tag, own, other, mine, theirs = _setup(client, admin)
    vol = _volunteer(client, mongo, [ObjectId(own["id"])])
    probe = {"name": theirs["name"], "age": 14, "village_id": own["id"], "household": {"father_name": f"Ramesh Kale {tag}"}}

    saved = mongo.app_settings.find_one({"key": "duplicate_matching"})
    # An admin widens matching to all villages from the Configuration page.
    mongo.app_settings.update_one({"key": "duplicate_matching"}, {"$set": {"value": {
        "fields": ["name", "age", "household.father_name"]}}}, upsert=True)
    try:
        # The admin now sees the other village's girl as a candidate, so the probe does match her...
        admin_hits = ok(client.post(f"{API}/girls/check-duplicates", headers=admin, json=probe))["candidates"]
        assert theirs["id"] in {x["girl"]["id"] for x in admin_hits}

        # ...but a volunteer of the first village is never shown her.
        vol_hits = ok(client.post(f"{API}/girls/check-duplicates", headers=vol, json=probe))["candidates"]
        assert theirs["id"] not in {x["girl"]["id"] for x in vol_hits}

        # Registering a look-alike does not leak her through the 409 "possible duplicates" answer.
        r = client.post(f"{API}/girls", headers=vol, json=probe)
        if r.status_code == 409:
            assert theirs["id"] not in {x["girl"]["id"] for x in r.json()["detail"]["candidates"]}
        else:
            assert r.status_code == 201, r.text
    finally:
        if saved:
            mongo.app_settings.replace_one({"key": "duplicate_matching"}, saved)
        else:
            mongo.app_settings.delete_one({"key": "duplicate_matching"})
