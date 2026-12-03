"""Admin who keeps field work, adding talukas, and the configurable daily-report activities."""

import uuid

from app.utils.dates import today_local

API = "/api/v1"


def ok(r, code=200):
    assert r.status_code == code, f"{r.status_code}: {r.text}"
    return r.json()


def _phone():
    return "9" + str(uuid.uuid4().int)[:9]


def _login(client, phone, password):
    r = client.post(f"{API}/auth/login", json={"identifier": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_volunteer_promoted_to_admin_1_keeps_field_work(client, admin):
    tag = uuid.uuid4().hex[:6]
    t = ok(client.post(f"{API}/talukas", headers=admin, json={"name": f"FW Taluka {tag}", "district": "Parbhani"}), 201)
    v1 = ok(client.post(f"{API}/villages", headers=admin, json={"name": f"FW Village A {tag}", "taluka_id": t["id"]}), 201)
    v2 = ok(client.post(f"{API}/villages", headers=admin, json={"name": f"FW Village B {tag}", "taluka_id": t["id"]}), 201)
    grp = ok(client.post(f"{API}/groups", headers=admin, json={"name": f"FW Group {tag}", "village_id": v1["id"], "group_type": "kishori"}), 201)

    phone, pwd = _phone(), "field-pass-1"
    vol = ok(client.post(f"{API}/users", headers=admin, json={
        "name": f"Field Tai {tag}", "phone": phone, "password": pwd, "role": "volunteer",
        "village_ids": [v1["id"], v2["id"]], "group_ids": [grp["id"]]}), 201)
    assert set(vol["village_ids"]) == {v1["id"], v2["id"]}

    promoted = ok(client.patch(f"{API}/users/{vol['id']}/role", headers=admin,
                               json={"role": "admin_1", "keep_field_duties": True}))
    assert promoted["role"] == "admin_1"
    assert promoted["field_worker"] is True
    assert set(promoted["village_ids"]) == {v1["id"], v2["id"]}
    assert promoted["group_ids"] == [grp["id"]]

    me = _login(client, phone, pwd)
    profile = ok(client.get(f"{API}/auth/me", headers=me))
    assert profile["role"] == "admin_1" and profile["field_worker"] is True
    assert {v["id"] for v in profile["villages"]} == {v1["id"], v2["id"]}

    # Admin-1 features: sees other users and every village.
    ok(client.get(f"{API}/users", headers=me))
    assert len(ok(client.get(f"{API}/villages", headers=me))) >= 2

    # Her volunteer work: own dashboard, report, history ...
    dash = ok(client.get(f"{API}/volunteers/me/dashboard", headers=me))
    assert dash["assigned"] is True
    assert {v["id"] for v in dash["villages"]} == {v1["id"], v2["id"]}
    ok(client.get(f"{API}/volunteers/me/report", headers=me))
    assert ok(client.get(f"{API}/volunteers/me/assignment-history", headers=me))

    # ... records home visits and daily reports for herself ...
    today = today_local().isoformat()
    visit = ok(client.post(f"{API}/home-visits", headers=me, json={
        "volunteer_id": vol["id"], "village_id": v1["id"], "visit_date": today, "status": "completed", "girl_ids": []}), 201)
    assert visit["volunteer_id"] == vol["id"]
    ok(client.post(f"{API}/activity-reports", headers=me, json={
        "volunteer_id": vol["id"], "village_id": v1["id"], "report_date": today, "activities": ["home_visit"]}), 201)

    # ... and is still listed with the volunteers of her villages (assignments, targets, attendance pickers).
    listed = ok(client.get(f"{API}/volunteers", headers=admin, params={"village_id": v1["id"]}))
    assert vol["id"] in [x["id"] for x in listed]
    ok(client.get(f"{API}/volunteers/{vol['id']}", headers=admin))

    # Admin-1 limits still apply: no deleting.
    assert client.delete(f"{API}/groups/{grp['id']}", headers=me).status_code == 403


def test_promotion_without_keeping_field_work_ends_assignments(client, admin):
    tag = uuid.uuid4().hex[:6]
    t = ok(client.post(f"{API}/talukas", headers=admin, json={"name": f"NF Taluka {tag}", "district": "Parbhani"}), 201)
    v = ok(client.post(f"{API}/villages", headers=admin, json={"name": f"NF Village {tag}", "taluka_id": t["id"]}), 201)
    vol = ok(client.post(f"{API}/users", headers=admin, json={
        "name": f"Plain Tai {tag}", "phone": _phone(), "password": "field-pass-1", "role": "volunteer",
        "village_ids": [v["id"]]}), 201)
    promoted = ok(client.patch(f"{API}/users/{vol['id']}/role", headers=admin, json={"role": "admin_1"}))
    assert promoted["role"] == "admin_1"
    assert not promoted.get("field_worker")
    assert promoted["village_ids"] == []
    listed = ok(client.get(f"{API}/volunteers", headers=admin))
    assert vol["id"] not in [x["id"] for x in listed]


def test_add_taluka(client, admin):
    tag = uuid.uuid4().hex[:6]
    name = f"Jintur {tag}"
    created = ok(client.post(f"{API}/talukas", headers=admin,
                             json={"name": f"  {name} ", "name_mr": "जिंतूर", "district": " Parbhani "}), 201)
    assert created["id"] and created["name"] == name and created["district"] == "Parbhani"
    assert isinstance(created["code"], int)
    assert name in [x["name"] for x in ok(client.get(f"{API}/talukas", headers=admin))]

    # Same name with other spacing or capitals is a duplicate.
    dup = client.post(f"{API}/talukas", headers=admin, json={"name": name.upper(), "district": "parbhani"})
    assert dup.status_code == 409 and "already exists" in dup.json()["detail"]

    # A deleted taluka disappears from the lists and can be added again (keeping its number).
    assert client.delete(f"{API}/talukas/{created['id']}", headers=admin).status_code == 204
    assert created["id"] not in [x["id"] for x in ok(client.get(f"{API}/talukas", headers=admin, params={"include_inactive": True}))]
    again = ok(client.post(f"{API}/talukas", headers=admin, json={"name": name, "district": "Parbhani"}), 201)
    assert again["id"] == created["id"] and again["code"] == created["code"] and again["is_active"] is True
    assert created["id"] in [x["id"] for x in ok(client.get(f"{API}/talukas", headers=admin))]

    # Villages can be added to it straight away.
    ok(client.post(f"{API}/villages", headers=admin, json={"name": f"Village {tag}", "taluka_id": again["id"]}), 201)


def test_activity_types_crud(client, admin):
    acts = ok(client.get(f"{API}/config/lookups", headers=admin, params={"type": "activity_type"}))
    by_code = {a["code"]: a for a in acts}
    for n in (1, 2, 3):
        assert by_code[f"activity_{n}"]["label"] == f"Activity {n}"

    code = f"sports_day_{uuid.uuid4().hex[:6]}"
    made = ok(client.post(f"{API}/config/lookups", headers=admin, json={
        "type": "activity_type", "code": code, "label": "Sports day", "label_mr": "क्रीडा दिन", "order": 20}), 201)
    renamed = ok(client.patch(f"{API}/config/lookups/{made['id']}", headers=admin, json={"label": "Sports meet"}))
    assert renamed["label"] == "Sports meet"

    # Only Super Admins may change the list.
    a1_phone = _phone()
    ok(client.post(f"{API}/users", headers=admin, json={
        "name": "Lookup Admin 1", "phone": a1_phone, "password": "admin-pass-1", "role": "admin_1"}), 201)
    a1 = _login(client, a1_phone, "admin-pass-1")
    assert client.post(f"{API}/config/lookups", headers=a1, json={
        "type": "activity_type", "code": "nope_activity", "label": "Nope"}).status_code == 403
    assert client.patch(f"{API}/config/lookups/{made['id']}", headers=a1, json={"label": "x"}).status_code == 403
    assert client.delete(f"{API}/config/lookups/{made['id']}", headers=a1).status_code == 403

    # Delete: gone from the lists and no longer accepted on new reports.
    assert client.delete(f"{API}/config/lookups/{made['id']}", headers=admin).status_code == 204
    listed = ok(client.get(f"{API}/config/lookups", headers=admin, params={"type": "activity_type", "include_inactive": True}))
    assert code not in [a["code"] for a in listed]

    # Adding the same code again brings it back.
    back = ok(client.post(f"{API}/config/lookups", headers=admin, json={
        "type": "activity_type", "code": code, "label": "Sports day"}), 201)
    assert back["id"] == made["id"] and back["is_active"] is True


def test_external_girl_duplicates_are_refused(client, admin):
    tag = uuid.uuid4().hex[:6]
    name = f"सीमा राम पाटील {tag}"
    first = ok(client.post(f"{API}/external-girls", headers=admin, json={"name": name, "location": "पुणे", "phone": "9876500001"}), 201)

    # Same girl typed with other vowel lengths, spacing or a different village spelling case: refused.
    same = client.post(f"{API}/external-girls", headers=admin, json={"name": f"सिमा  राम पाटिल {tag}", "location": "पुणे "})
    assert same.status_code == 409 and "already in the external girls list" in same.json()["detail"]
    # Same phone, other village: refused.
    assert client.post(f"{API}/external-girls", headers=admin,
                       json={"name": name, "location": "नाशिक", "phone": "+91 98765 00001"}).status_code == 409

    # Same name in another village with another phone is a different girl.
    other = ok(client.post(f"{API}/external-girls", headers=admin, json={"name": name, "location": "नाशिक", "phone": "9876500002"}), 201)

    # Editing one into a copy of the other is refused; editing her own details is fine.
    assert client.patch(f"{API}/external-girls/{other['id']}", headers=admin, json={"location": "पुणे"}).status_code == 409
    ok(client.patch(f"{API}/external-girls/{first['id']}", headers=admin, json={"location": "पुणे शहर", "notes": "x"}))
