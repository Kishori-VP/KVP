"""Programme master data: talukas, villages, Kishori / Bal Panchayat groups (PRD 4.2, 4.18)."""

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pymongo.errors import DuplicateKeyError

from app.core.deps import (
    ADMIN_ROLES, CurrentUser, Db, Pagination, Stakeholder, bal_panchayat_scope, can_see_group_members, field_workers,
    group_scope,
    user_village_ids, village_scope,
)
from app.core.permissions import Role
from app.db import collections as c
from app.schemas.master import (
    ChildCreate,
    ChildUpdate,
    GroupCreate,
    GroupType,
    GroupUpdate,
    TalukaCreate,
    TalukaUpdate,
    VillageCreate,
    VillageLocationsUpdate,
    VillageUpdate,
)
from app.services import audit
from app.services.counters import next_code
from app.services.lookups import MANDATORY_CONTACT_CATEGORIES
from app.utils.dates import utcnow
from app.utils.gender import clean_child_name, infer_gender
from app.utils.mongo import ObjectIdStr, diff, get_or_404, oid, oids, paginate, serialize
from app.utils.translit import to_latin

router = APIRouter(tags=["master data"])


def _conflict(what: str) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, f"{what} already exists")


async def _update(db, coll: str, id_: str, label: str, updates: dict, actor: dict, entity: str) -> dict:
    before = await get_or_404(db[coll], id_, label)
    if not updates:
        return serialize(before)
    updates["updated_at"] = utcnow()
    try:
        await db[coll].update_one({"_id": before["_id"]}, {"$set": updates})
    except DuplicateKeyError:
        raise _conflict(label)
    after = await db[coll].find_one({"_id": before["_id"]})
    await audit.log(db, actor, "update", entity, before["_id"], f"Updated {label.lower()} {after.get('name')}",
                    diff(before, after))
    return serialize(after)


# ---------------------------------------------------------------- talukas

def _same_name(value: str) -> dict:
    """Case- and space-insensitive exact match, so "Selu" and " selu " are the same taluka."""
    return {"$regex": rf"^\s*{re.escape(value.strip())}\s*$", "$options": "i"}


@router.post("/talukas", status_code=status.HTTP_201_CREATED)
async def create_taluka(body: TalukaCreate, db: Db, actor: Stakeholder):
    from app.core.deps import is_super_admin
    if not is_super_admin(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can manage talukas")
    data = body.model_dump()
    for key in ("name", "name_mr", "district", "district_mr", "state"):
        if isinstance(data.get(key), str):
            data[key] = data[key].strip() or None
    if not data.get("name") or len(data["name"]) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Taluka name must have at least 2 letters")
    if not data.get("district") or len(data["district"]) < 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "District must have at least 2 letters")
    data["state"] = data.get("state") or "Maharashtra"
    now = utcnow()
    match = {"name": _same_name(data["name"]), "district": _same_name(data["district"])}

    existing = await db[c.TALUKAS].find_one({**match, "is_deleted": {"$ne": True}})
    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Taluka {existing['name']} already exists in {existing['district']} district")

    # A taluka that was deleted earlier is brought back (same number, so existing Girl IDs stay valid)
    # instead of failing on the unique name + district index.
    deleted = await db[c.TALUKAS].find_one({**match, "is_deleted": True})
    if deleted:
        restore = {**data, "is_deleted": False, "updated_at": now}
        try:
            await db[c.TALUKAS].update_one({"_id": deleted["_id"]},
                                           {"$set": restore, "$unset": {"deleted_at": "", "deleted_by": ""}})
        except DuplicateKeyError:
            raise _conflict("Taluka")
        await audit.log(db, actor, "create", "taluka", deleted["_id"], f"Restored deleted taluka {data['name']}")
        return serialize(await db[c.TALUKAS].find_one({"_id": deleted["_id"]}))

    doc = {**data, "code": await next_code(db, c.TALUKAS, {}), "created_at": now, "updated_at": now}
    try:
        res = await db[c.TALUKAS].insert_one(doc)
    except DuplicateKeyError:
        raise _conflict("Taluka")
    doc["_id"] = res.inserted_id
    await audit.log(db, actor, "create", "taluka", res.inserted_id, f"Created taluka {data['name']}")
    return serialize(doc)


@router.get("/talukas")
async def list_talukas(db: Db, _: CurrentUser, district: str | None = None, include_inactive: bool = False):
    query: dict = {"is_deleted": {"$ne": True}}
    if not include_inactive:
        query["is_active"] = True
    if district:
        query["district"] = district
    talukas = await db[c.TALUKAS].find(query).sort("name", 1).to_list()
    counts = {
        d["_id"]: d["n"]
        async for d in await db[c.VILLAGES].aggregate([
            {"$match": {"is_deleted": {"$ne": True}}},
            {"$group": {"_id": "$taluka_id", "n": {"$sum": 1}}},
        ])
    }
    return [{**serialize(t), "village_count": counts.get(t["_id"], 0)} for t in talukas]


@router.get("/districts")
async def list_districts(db: Db, _: CurrentUser):
    """District -> taluka hierarchy."""
    pipeline = [
        {"$match": {"is_active": True, "is_deleted": {"$ne": True}}},
        {"$sort": {"name": 1}},
        {"$group": {"_id": "$district", "talukas": {"$push": {"id": {"$toString": "$_id"}, "name": "$name",
                                                              "name_mr": "$name_mr"}}}},
        {"$sort": {"_id": 1}},
    ]
    return [{"district": d["_id"], "talukas": d["talukas"]} async for d in await db[c.TALUKAS].aggregate(pipeline)]


@router.patch("/talukas/{taluka_id}")
async def update_taluka(taluka_id: str, body: TalukaUpdate, db: Db, actor: Stakeholder):
    from app.core.deps import is_super_admin
    if not is_super_admin(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can manage talukas")
    updates = body.model_dump(exclude_unset=True)
    result = await _update(db, c.TALUKAS, taluka_id, "Taluka", updates, actor, "taluka")
    if "district" in updates:
        await db[c.VILLAGES].update_many({"taluka_id": oid(taluka_id)}, {"$set": {"district": updates["district"]}})
    return result


@router.delete("/talukas/{taluka_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_taluka(taluka_id: str, db: Db, actor: Stakeholder):
    from app.core.deps import check_can_delete
    check_can_delete(actor)
    taluka = await get_or_404(db[c.TALUKAS], taluka_id, "Taluka", {"is_deleted": {"$ne": True}})
    now = utcnow()
    await db[c.TALUKAS].update_one(
        {"_id": taluka["_id"]},
        {"$set": {"is_deleted": True, "is_active": False, "deleted_at": now, "deleted_by": actor["_id"]}}
    )
    await audit.log(db, actor, "delete", "taluka", taluka["_id"], f"Deleted taluka {taluka['name']}")


# ---------------------------------------------------------------- villages

@router.post("/villages", status_code=status.HTTP_201_CREATED)
async def create_village(body: VillageCreate, db: Db, actor: Stakeholder):
    from app.core.deps import is_super_admin
    if not is_super_admin(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can manage villages")
    taluka = await get_or_404(db[c.TALUKAS], body.taluka_id, "Taluka", {"is_deleted": {"$ne": True}})
    now = utcnow()
    doc = {
        **body.model_dump(exclude={"taluka_id", "location"}),
        "taluka_id": taluka["_id"],
        "district": taluka["district"],
        "location": body.location.model_dump() if body.location else None,
        # Village number within its taluka, used in Girl IDs (KVP-<taluka>-<village>-<girl>).
        "code": await next_code(db, c.VILLAGES, {"taluka_id": taluka["_id"]}),
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db[c.VILLAGES].insert_one(doc)
    except DuplicateKeyError:
        raise _conflict("Village in this taluka")
    await audit.log(db, actor, "create", "village", res.inserted_id, f"Created village {body.name}")
    return serialize(doc)


@router.get("/villages")
async def list_villages(
    db: Db,
    user: CurrentUser,
    taluka_id: ObjectIdStr | None = None,
    district: str | None = None,
    status_: str | None = Query(None, alias="status"),
    q: str | None = None,
):
    query: dict = {"is_deleted": {"$ne": True}, **village_scope(user, "_id")}
    if taluka_id:
        query["taluka_id"] = oid(taluka_id)
    if district:
        query["district"] = district
    if status_:
        query["status"] = status_
    if q:
        rx = {"$regex": re.escape(q), "$options": "i"}
        query["$or"] = [{"name": rx}, {"name_mr": rx}, {"aliases": rx}, {"hamlets": rx}]
    villages = await db[c.VILLAGES].find(query).sort("name", 1).to_list()
    ids = [v["_id"] for v in villages]

    async def count_by(coll, match):
        pipeline = [{"$match": {"village_id": {"$in": ids}, **match}}, {"$group": {"_id": "$village_id", "n": {"$sum": 1}}}]
        return {d["_id"]: d["n"] async for d in await db[coll].aggregate(pipeline)}

    girls = await count_by(c.GIRLS, {"is_deleted": {"$ne": True}})
    groups = await count_by(c.GROUPS, {"group_type": "kishori", "is_active": True})
    vol_pipeline = [
        {"$match": field_workers({"is_active": True})},
        {"$project": {"vids": {"$cond": [{"$gt": [{"$size": {"$ifNull": ["$village_ids", []]}}, 0]}, "$village_ids", ["$village_id"]]}}},
        {"$unwind": "$vids"},
        {"$match": {"vids": {"$in": ids}}},
        {"$group": {"_id": "$vids", "n": {"$sum": 1}}},
    ]
    vols = {d["_id"]: d["n"] async for d in await db[c.USERS].aggregate(vol_pipeline)}
    talukas = {t["_id"]: t for t in await db[c.TALUKAS].find().to_list()}
    return [
        {
            **serialize(v),
            "taluka_name": talukas.get(v["taluka_id"], {}).get("name"),
            "girl_count": girls.get(v["_id"], 0),
            "kishori_group_count": groups.get(v["_id"], 0),
            "volunteer_count": vols.get(v["_id"], 0),
        }
        for v in villages
    ]


@router.put("/villages/locations")
async def bulk_update_locations(body: VillageLocationsUpdate, db: Db, actor: Stakeholder):
    """Set coordinates (and PIN codes) for many villages at once, for the village map."""
    from app.core.deps import is_super_admin
    if not is_super_admin(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can update village locations")
    ids = [oid(i.village_id) for i in body.items]
    found = {v["_id"]: v async for v in db[c.VILLAGES].find({"_id": {"$in": ids}})}
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Unknown villages: {missing}")
    now = utcnow()
    for item in body.items:
        v = found[oid(item.village_id)]
        sets = {"location": {"lat": item.lat, "lng": item.lng}, "updated_at": now}
        if item.pin_code:
            sets["pin_code"] = item.pin_code
        await db[c.VILLAGES].update_one({"_id": v["_id"]}, {"$set": sets})
        await audit.log(db, actor, "update", "village", v["_id"], f"Set location for {v['name']}",
                        diff(v, {**v, **sets}, ["location", "pin_code"]))
    return {"updated": len(body.items)}


@router.get("/villages/{village_id}")
async def get_village(village_id: str, db: Db, user: CurrentUser):
    if user["role"] == Role.VOLUNTEER and oid(village_id) not in user_village_ids(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not your assigned village")
    village = await get_or_404(db[c.VILLAGES], village_id, "Village", {"is_deleted": {"$ne": True}})
    vid = village["_id"]
    taluka = await db[c.TALUKAS].find_one({"_id": village["taluka_id"]})
    groups = await db[c.GROUPS].find({"$or": [{"village_id": vid}, {"member_village_ids": vid}]}).sort(
        [("group_type", 1), ("name", 1)]).to_list()
    volunteers = await db[c.USERS].find(
        field_workers({"$or": [{"village_ids": vid}, {"village_id": vid}]}),
        {"name": 1, "phone": 1, "is_active": 1, "group_ids": 1}
    ).to_list()
    contacts = await db[c.CONTACTS].find({"village_id": vid, "is_active": True}).to_list()
    present = {ct["category"] for ct in contacts}
    girl_counts = {
        d["_id"]: d["n"]
        async for d in await db[c.GIRLS].aggregate([
            {"$match": {"village_id": vid, "is_deleted": {"$ne": True}}},
            {"$group": {"_id": "$group_id", "n": {"$sum": 1}}},
        ])
    }
    bp_counts = {
        d["_id"]: d["n"]
        async for d in await db[c.GIRLS].aggregate([
            {"$match": {"village_id": vid, "is_deleted": {"$ne": True}, "bal_panchayat_id": {"$ne": None}}},
            {"$group": {"_id": "$bal_panchayat_id", "n": {"$sum": 1}}},
        ])
    }
    return {
        **serialize(village),
        "taluka": serialize(taluka),
        "girl_count": sum(girl_counts.values()),
        "girls_without_group": girl_counts.get(None, 0),
        "groups": [{**serialize({k: v for k, v in g.items() if k != "members"}),
                    "girl_count": girl_counts.get(g["_id"], 0) + bp_counts.get(g["_id"], 0),
                    "member_count": len(g.get("members", []))} for g in groups],
        "volunteers": serialize(volunteers),
        "contacts": serialize(contacts),
        "missing_mandatory_contacts": [cat for cat in MANDATORY_CONTACT_CATEGORIES if cat not in present],
    }


@router.patch("/villages/{village_id}")
async def update_village(village_id: str, body: VillageUpdate, db: Db, actor: Stakeholder):
    from app.core.deps import is_super_admin
    if not is_super_admin(actor):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Super Admin can update villages")
    updates = body.model_dump(exclude_unset=True)
    if "taluka_id" in updates:
        taluka = await get_or_404(db[c.TALUKAS], updates["taluka_id"], "Taluka")
        updates["taluka_id"] = taluka["_id"]
        updates["district"] = taluka["district"]
    if updates.get("location") is not None:
        updates["location"] = body.location.model_dump()
    result = await _update(db, c.VILLAGES, village_id, "Village", updates, actor, "village")
    if "taluka_id" in updates:
        # Keep denormalised taluka references in sync.
        vid = oid(village_id)
        new_taluka = updates["taluka_id"]
        for coll in (c.GIRLS, c.CONTACTS, c.CASES, c.EVENTS, c.HOME_VISITS, c.ACTIVITY_REPORTS, c.GROUPS):
            await db[coll].update_many({"village_id": vid}, {"$set": {"taluka_id": new_taluka}})
        await db[c.USERS].update_many(
            {"$or": [{"village_id": vid}, {"village_ids": vid}]},
            {"$set": {"taluka_id": new_taluka}}
        )
        await db[c.TARGETS].update_many(
            {"$or": [{"village_id": vid}, {"village_ids": vid}]},
            {"$set": {"taluka_id": new_taluka}}
        )
    return result


@router.delete("/villages/{village_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_village(village_id: str, db: Db, actor: Stakeholder):
    from app.core.deps import check_can_delete
    check_can_delete(actor)
    village = await get_or_404(db[c.VILLAGES], village_id, "Village", {"is_deleted": {"$ne": True}})
    now = utcnow()
    await db[c.VILLAGES].update_one(
        {"_id": village["_id"]},
        {"$set": {"is_deleted": True, "status": "inactive", "deleted_at": now, "deleted_by": actor["_id"]}}
    )
    await audit.log(db, actor, "delete", "village", village["_id"], f"Deleted village {village['name']}")


# ---------------------------------------------------------------- groups

async def next_group_number(db, village: dict, group_type: str) -> str:
    """Group numbers follow the village code: 01-12-K03 is the 3rd Kishori group of village 12 in taluka 01,
    01-12-BP01 its first Bal Panchayat."""
    taluka = await db[c.TALUKAS].find_one({"_id": village["taluka_id"]}, {"code": 1})
    prefix = f"{int(taluka.get('code') or 0):02d}-{int(village.get('code') or 0):02d}-{'K' if group_type == 'kishori' else 'BP'}"
    taken = await db[c.GROUPS].distinct("group_number", {"group_number": {"$regex": f"^{prefix}" + r"\d+$"}})
    n = max((int(x[len(prefix):]) for x in taken), default=0) + 1
    return f"{prefix}{n:02d}"


async def _member_villages(db, ids: list, home_village_id) -> list:
    """Validate a group's member villages; the home village itself is never listed."""
    members = [v for v in dict.fromkeys(oids(ids)) if v != home_village_id]
    if members and await db[c.VILLAGES].count_documents({"_id": {"$in": members}}) != len(members):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member village not found")
    return members


@router.post("/groups", status_code=status.HTTP_201_CREATED)
async def create_group(body: GroupCreate, db: Db, actor: Stakeholder):
    from app.core.deps import check_not_read_only
    check_not_read_only(actor)
    village = await get_or_404(db[c.VILLAGES], body.village_id, "Village")
    vol_id = await _check_responsible(db, body.responsible_volunteer_id, village["_id"])
    members = await _member_villages(db, body.member_village_ids, village["_id"])
    now = utcnow()
    if not body.group_number:
        body.group_number = await next_group_number(db, village, body.group_type)
    doc = {
        **body.model_dump(exclude={"village_id", "member_village_ids", "responsible_volunteer_id", "meeting_schedule"}),
        "member_village_ids": members,
        "name_en": to_latin(body.name),
        "village_id": village["_id"],
        "taluka_id": village["taluka_id"],
        "responsible_volunteer_id": vol_id,
        "meeting_schedule": body.meeting_schedule.model_dump() if body.meeting_schedule else None,
        "created_at": now,
        "updated_at": now,
    }
    try:
        res = await db[c.GROUPS].insert_one(doc)
    except DuplicateKeyError:
        raise _conflict("A group with this name in this village")
    if vol_id:
        await db[c.USERS].update_one({"_id": vol_id}, {"$addToSet": {"group_ids": res.inserted_id}})
    await audit.log(db, actor, "create", "group", res.inserted_id, f"Created {body.group_type} group {body.name}")
    return serialize(doc)


async def _check_responsible(db, volunteer_id, village_id):
    if not volunteer_id:
        return None
    vol = await db[c.USERS].find_one(field_workers({"_id": oid(volunteer_id)}))
    if not vol:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Volunteer not found")
    if village_id not in user_village_ids(vol):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Responsible volunteer must be assigned to this village")
    return vol["_id"]


async def _add_member_counts(db, groups: list[dict]) -> None:
    """girls_count / boys_count per group. A registered girl who is also listed as a Bal Panchayat member counts once."""
    ids = [oid(g["id"]) for g in groups]
    girls: dict = {i: set() for i in ids}
    async for g in db[c.GIRLS].find({"$or": [{"group_id": {"$in": ids}}, {"bal_panchayat_id": {"$in": ids}}],
                                     "is_deleted": {"$ne": True}}, {"group_id": 1, "bal_panchayat_id": 1}):
        for gid in (g.get("group_id"), g.get("bal_panchayat_id")):
            if gid in girls:
                girls[gid].add(str(g["_id"]))
    for g in groups:
        members = g.get("members") or []
        listed = {m["girl_id"] for m in members if m.get("girl_id")}
        unregistered = sum(1 for m in members if not m.get("girl_id") and m.get("gender") == "girl")
        g["girls_count"] = len(girls[oid(g["id"])] | listed) + unregistered
        g["boys_count"] = sum(1 for m in members if m.get("gender") == "boy")


@router.get("/groups")
async def list_groups(
    db: Db,
    user: CurrentUser,
    pg: Pagination,
    village_id: ObjectIdStr | None = None,
    taluka_id: ObjectIdStr | None = None,
    group_type: GroupType | None = None,
    responsible_volunteer_id: ObjectIdStr | None = None,
    include_inactive: bool = False,
    home_village_only: bool = Query(False, description="Only groups based in the village(s), not shared into them"),
    with_counts: bool = Query(False, description="Admins: add girls_count and boys_count to each group"),
):
    scope = bal_panchayat_scope(user, village_id) if home_village_only else group_scope(user, village_id)
    if home_village_only and village_id and user.get("role") in ADMIN_ROLES:
        scope = {"village_id": oid(village_id)}
    query: dict = {"is_deleted": {"$ne": True}, **scope}
    if taluka_id:
        query["taluka_id"] = oid(taluka_id)
    if group_type:
        query["group_type"] = group_type
    if responsible_volunteer_id:
        query["responsible_volunteer_id"] = oid(responsible_volunteer_id)
    if not include_inactive:
        query["is_active"] = True
    out = await paginate(db[c.GROUPS], query, pg.page, pg.page_size, sort=[("group_number", 1), ("name", 1)])
    if with_counts and user.get("role") in ADMIN_ROLES:
        await _add_member_counts(db, out["items"])
    return out


@router.get("/children")
async def list_children(
    db: Db,
    user: CurrentUser,
    pg: Pagination,
    village_id: ObjectIdStr | None = None,
    group_id: ObjectIdStr | None = None,
    gender: Literal["boy", "girl"] | None = None,
    q: str | None = None,
    registered: bool | None = Query(None, description="true: linked to a registered girl; false: not registered"),
):
    """Every child in a Bal Panchayat, boys included (members are kept on the group)."""
    match: dict = {"is_deleted": {"$ne": True}, **bal_panchayat_scope(user, village_id), "group_type": "bal_panchayat"}
    if group_id:
        match["_id"] = oid(group_id)
    child: dict = {}
    if gender:
        child["members.gender"] = gender
    if q:
        child["members.name"] = {"$regex": re.escape(q.strip()), "$options": "i"}
    if registered is not None:
        child["members.girl_id"] = {"$ne": None} if registered else None
    rows = await (await db[c.GROUPS].aggregate([
        {"$match": match},
        {"$unwind": "$members"},
        {"$match": child},
        {"$sort": {"village_id": 1, "name": 1, "members.name": 1}},
        {"$facet": {
            "total": [{"$count": "n"}],
            "items": [{"$skip": (pg.page - 1) * pg.page_size}, {"$limit": pg.page_size},
                      {"$project": {"member": "$members", "group_id": "$_id", "group_name": "$name",
                                    "group_name_en": "$name_en", "village_id": 1}}],
        }},
    ])).to_list()
    data = rows[0] if rows else {"total": [], "items": []}
    villages = {v["_id"]: v for v in await db[c.VILLAGES].find(
        {"_id": {"$in": list({r["village_id"] for r in data["items"]})}}, {"name": 1, "name_mr": 1}).to_list()}
    items = [{**serialize(r["member"]),
              "id": str(r["member"].get("_id", r["member"].get("id", ""))) or f"{r['group_id']}-{i}",
              "member_id": str(r["member"].get("_id", r["member"].get("id", ""))) or r["member"].get("name"),
              "group_id": str(r["group_id"]),
              "name_en": to_latin(r["member"].get("name")),
              "group": {"id": str(r["group_id"]), "name": r["group_name"], "name_en": r.get("group_name_en")},
              "village": serialize(villages.get(r["village_id"]))} for i, r in enumerate(data["items"])]
    return {"items": items, "total": data["total"][0]["n"] if data["total"] else 0, "page": pg.page, "page_size": pg.page_size}


@router.get("/groups/{group_id}")
async def get_group(group_id: str, db: Db, user: CurrentUser):
    group = await get_or_404(db[c.GROUPS], group_id, "Group", {"is_deleted": {"$ne": True}, **group_scope(user)})
    girls = await db[c.GIRLS].find(
        {"$or": [{"group_id": group["_id"]}, {"bal_panchayat_id": group["_id"]}], "is_deleted": {"$ne": True},
         **village_scope(user)},
        {"girl_code": 1, "name": 1, "name_en": 1, "name_mr": 1, "dob": 1, "age": 1},
    ).sort("girl_code", 1).to_list()
    # Bal Panchayat lists include boys, who are not registered beneficiaries; every child is kept as a member.
    if not can_see_group_members(user, group):
        group["members"] = []  # another village's group shared into theirs: its children stay hidden
    members = group.get("members", [])
    return {**serialize(group), "girls": serialize(girls), "girl_count": len(girls), "member_count": len(members)}


@router.patch("/groups/{group_id}")
async def update_group(group_id: str, body: GroupUpdate, db: Db, actor: Stakeholder):
    from app.core.deps import check_not_read_only
    check_not_read_only(actor)
    group = await get_or_404(db[c.GROUPS], group_id, "Group")
    updates = body.model_dump(exclude_unset=True)
    if "responsible_volunteer_id" in updates:
        new_vol = await _check_responsible(db, updates["responsible_volunteer_id"], group["village_id"])
        updates["responsible_volunteer_id"] = new_vol
        old_vol = group.get("responsible_volunteer_id")
        if old_vol and old_vol != new_vol:
            await db[c.USERS].update_one({"_id": old_vol}, {"$pull": {"group_ids": group["_id"]}})
        if new_vol:
            await db[c.USERS].update_one({"_id": new_vol}, {"$addToSet": {"group_ids": group["_id"]}})
    if updates.get("meeting_schedule") is not None:
        updates["meeting_schedule"] = body.meeting_schedule.model_dump()
    if updates.get("name"):
        updates["name_en"] = to_latin(updates["name"])
    if updates.get("member_village_ids") is not None:
        updates["member_village_ids"] = await _member_villages(db, updates["member_village_ids"], group["village_id"])
    elif "member_village_ids" in updates:
        updates["member_village_ids"] = []
    return await _update(db, c.GROUPS, group_id, "Group", updates, actor, "group")



@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_group(group_id: str, db: Db, actor: Stakeholder):
    from app.core.deps import check_can_delete
    check_can_delete(actor)
    group = await get_or_404(db[c.GROUPS], group_id, "Group", {"is_deleted": {"$ne": True}})
    now = utcnow()
    await db[c.GROUPS].update_one(
        {"_id": group["_id"]},
        {"$set": {"is_deleted": True, "is_active": False, "deleted_at": now, "deleted_by": actor["_id"]}}
    )
    await db[c.USERS].update_many({"group_ids": group["_id"]}, {"$pull": {"group_ids": group["_id"]}})
    await audit.log(db, actor, "delete", "group", group["_id"], f"Deleted group {group['name']}")


@router.post("/children", status_code=status.HTTP_201_CREATED)
async def create_child(body: ChildCreate, db: Db, actor: Stakeholder):
    from app.core.deps import check_not_read_only
    check_not_read_only(actor)
    from bson import ObjectId
    group = await get_or_404(db[c.GROUPS], body.group_id, "Group", {"is_deleted": {"$ne": True}})
    if group.get("group_type") != "bal_panchayat":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Children can only be added to Bal Panchayat groups")
    cid = ObjectId()
    c_name = clean_child_name(body.name)
    c_gender = body.gender or infer_gender(c_name)
    child_doc = {
        "_id": cid,
        "id": str(cid),
        "name": c_name,
        "name_en": to_latin(c_name),
        "standard": body.standard.strip() if body.standard else None,
        "phone": body.phone.strip() if body.phone else None,
        "gender": c_gender,
        "girl_id": None if c_gender == "boy" else (oid(body.girl_id) if body.girl_id else None),
        "age": body.age,
        "created_at": utcnow(),
    }
    await db[c.GROUPS].update_one({"_id": group["_id"]}, {"$push": {"members": child_doc}})
    await audit.log(db, actor, "create", "child", cid, f"Added child {body.name} to {group['name']}")
    return serialize(child_doc)


@router.patch("/children/{group_id}/{member_id}")
async def update_child(group_id: str, member_id: str, body: ChildUpdate, db: Db, actor: Stakeholder):
    from app.core.deps import check_not_read_only
    check_not_read_only(actor)
    from bson import ObjectId
    group = await get_or_404(db[c.GROUPS], group_id, "Group")
    members = group.get("members", [])
    found_idx = -1
    for idx, m in enumerate(members):
        m_id = str(m.get("_id", m.get("id", "")))
        if m_id == member_id or f"{group_id}-{idx}" == member_id or m.get("name") == member_id:
            found_idx = idx
            break
    if found_idx == -1:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Child not found in group")
    curr = dict(members[found_idx])
    updates = body.model_dump(exclude_unset=True)
    if "name" in updates and updates["name"]:
        curr["name"] = clean_child_name(updates["name"])
        curr["name_en"] = to_latin(curr["name"])
        if "gender" not in updates:
            curr["gender"] = infer_gender(curr["name"])
    if "standard" in updates:
        curr["standard"] = updates["standard"]
    if "phone" in updates:
        curr["phone"] = updates["phone"]
    if "gender" in updates:
        curr["gender"] = updates["gender"]
    if curr.get("gender") == "boy":
        curr["girl_id"] = None
    elif "girl_id" in updates:
        curr["girl_id"] = oid(updates["girl_id"]) if updates["girl_id"] else None
    if "age" in updates:
        curr["age"] = updates["age"]
    curr["updated_at"] = utcnow()
    if "_id" not in curr:
        curr["_id"] = ObjectId()
    curr["id"] = str(curr["_id"])
    members[found_idx] = curr
    await db[c.GROUPS].update_one({"_id": group["_id"]}, {"$set": {"members": members}})
    await audit.log(db, actor, "update", "child", curr["_id"], f"Updated child {curr.get('name')} in {group['name']}")
    return serialize(curr)


@router.delete("/children/{group_id}/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_child(group_id: str, member_id: str, db: Db, actor: Stakeholder):
    from app.core.deps import check_can_delete
    check_can_delete(actor)
    group = await get_or_404(db[c.GROUPS], group_id, "Group")
    members = group.get("members", [])
    new_members = []
    removed = None
    for idx, m in enumerate(members):
        m_id = str(m.get("_id", m.get("id", "")))
        if (m_id == member_id or f"{group_id}-{idx}" == member_id or m.get("name") == member_id) and removed is None:
            removed = m
        else:
            new_members.append(m)
    if not removed:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Child not found in group")
    await db[c.GROUPS].update_one({"_id": group["_id"]}, {"$set": {"members": new_members}})
    await audit.log(db, actor, "delete", "child", group["_id"], f"Deleted child {removed.get('name')} from {group['name']}")
