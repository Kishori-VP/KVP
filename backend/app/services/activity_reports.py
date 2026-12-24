"""Reports about what happened in each village: the weekly activity report and the drill-down report."""

from collections import defaultdict
from datetime import date

from pymongo.asynchronous.database import AsyncDatabase

from app.db import collections as c
from app.services.events import event_gat_names, gat_label, local_day_bounds, member_id, oid_or_none, summarize_attendance
from app.services.metrics import NOT_REJECTED
from app.utils.dates import day_range, local_tz

# A daily report and an event often describe the same work. An activity ticked in the daily report is
# left out when that village already has an event of one of these types on the same day.
SAME_WORK = {
    "kishori_group_meeting": {"kishori_meeting"},
    "bal_panchayat": {"bal_panchayat_meeting"},
    "health_camp": {"health_camp", "hb_checkup"},
    "leadership_activity": {"leadership_training"},
    "awareness_session": {"awareness_session"},
    "stakeholder_meeting": {"stakeholder_meeting"},
}
GROUP_ACTIVITIES = {"kishori_group_meeting": "kishori", "bal_panchayat": "bal_panchayat"}


def _col(key: str, label: str) -> dict:
    return {"key": key, "label": label}


def counted(n: int, word: str) -> str:
    """"1 girl", "2 girls"; words are given in the plural."""
    return f"{n} {word if n != 1 else 'activity or visit' if word == 'activities and visits' else word[:-1]}"


async def _labels(db, type_: str) -> dict:
    return {d["code"]: d["label"] async for d in db[c.LOOKUPS].find({"type": type_})}


def _event_text(ev: dict, type_label: str, gats: str | None) -> str:
    att = summarize_attendance(ev)
    title = (ev.get("title") or "").strip()
    text = type_label if not title or title.lower() == type_label.lower() else f"{type_label}: {title}"
    if gats and gats not in text:
        text += f" [{gats}]"
    present = [counted(n, word) for n, word in ((att["girls_present"], "girls"), (att["boys_present"], "boys"),
                                             (att["other_participants"], "others")) if n]
    return f"{text} – {', '.join(present)}" if present else text


async def activities_by_day(db: AsyncDatabase, village_ids: list, start: date, end: date) -> dict:
    """{(village_id, date): [text, ...]} for completed events, completed home visits and daily reports."""
    out: dict = defaultdict(list)
    event_types: dict = defaultdict(set)
    ls, le = local_day_bounds(start, end)
    s, e = day_range(start, end)
    in_scope = {"village_id": {"$in": village_ids}}

    type_labels = await _labels(db, "event_type")
    events = await db[c.EVENTS].find({**in_scope, "is_deleted": {"$ne": True}, "status": "completed",
                                      "start_at": {"$gte": ls, "$lt": le}, **NOT_REJECTED}).sort("start_at", 1).to_list()
    gats = await event_gat_names(db, events)
    for ev in events:
        key = (ev["village_id"], ev["start_at"].astimezone(local_tz()).date())
        event_types[key].add(ev["event_type"])
        out[key].append(_event_text(ev, type_labels.get(ev["event_type"], ev["event_type"]), gats.get(ev["_id"])))

    visits: dict = defaultdict(lambda: [0, set()])
    async for hv in db[c.HOME_VISITS].find({**in_scope, "status": "completed", "visit_date": {"$gte": s, "$lt": e},
                                            **NOT_REJECTED}, {"village_id": 1, "visit_date": 1, "girl_ids": 1}):
        entry = visits[(hv["village_id"], hv["visit_date"].date())]
        entry[0] += 1
        entry[1].update(hv.get("girl_ids") or [])

    act_labels = await _labels(db, "activity_type")
    reports = await db[c.ACTIVITY_REPORTS].find({**in_scope, "report_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}
                                                ).sort("report_date", 1).to_list()
    met = {g for r in reports for g in r.get("group_ids") or []}
    groups = {g["_id"]: g async for g in db[c.GROUPS].find({"_id": {"$in": list(met)}}, {"name": 1, "group_type": 1})}
    reported_visits: dict = defaultdict(int)
    for r in reports:
        key = (r["village_id"], r["report_date"].date())
        for code in r.get("activities") or []:
            if code == "home_visit":
                continue  # counted below, together with the visit records
            if event_types[key] & SAME_WORK.get(code, set()):
                continue
            text = act_labels.get(code, code)
            if code in GROUP_ACTIVITIES:
                names = [gat_label(groups[g]) for g in r.get("group_ids") or []
                         if g in groups and groups[g].get("group_type") == GROUP_ACTIVITIES[code]]
                if names:
                    text += f" [{', '.join(names)}]"
                if r.get("girls_present"):
                    text += f" – {counted(r['girls_present'], 'girls')}"
            elif code == "health_camp" and r.get("health_camp_name"):
                text += f": {r['health_camp_name']}"
            if text not in out[key]:
                out[key].append(text)
        reported_visits[key] += r.get("home_visits_count") or (1 if "home_visit" in (r.get("activities") or []) else 0)
    for key in {*visits, *(k for k, n in reported_visits.items() if n)}:
        count, girls = visits[key] if key in visits else (reported_visits[key], set())
        out[key].append(f"Home visits: {count}" + (f" ({counted(len(girls), 'girls')})" if girls else ""))
    return {k: v for k, v in out.items() if v}


async def weekly_activity(db, start, end, period, scope):
    """One line per village and day: Village Name | Date | Activities conducted."""
    villages = scope["villages"]
    by_day = await activities_by_day(db, [v["_id"] for v in villages], start, end)
    rows, idle = [], []
    for v in villages:
        days = sorted(d for vid, d in by_day if vid == v["_id"])
        if not days:
            idle.append(v["name"])
        rows += [{"village": v["name"], "date": d, "activities": "; ".join(by_day[(v["_id"], d)])} for d in days]
    return {
        "summary": [{"label": "Villages with activity", "value": f"{len(villages) - len(idle)} of {len(villages)}"},
                    {"label": "Activities conducted", "value": sum(len(x) for x in by_day.values())}],
        "sections": [{"title": "Activities by village", "columns": [
            _col("village", "Village Name"), _col("date", "Date"), _col("activities", "Activities conducted")],
            "rows": rows}],
        "notes": [f"No activity recorded in: {', '.join(idle)}."] if idle else [],
    }


GROUP_TYPE_LABELS = {"kishori": "Kishori", "bal_panchayat": "Bal Panchayat"}
NO_GAT = "Not in any gat"


async def _member_activities(db, start: date, end: date) -> tuple[dict, dict]:
    """What each girl (by girl id) and each unregistered Bal Panchayat child (by member id) took part in."""
    girls: dict = defaultdict(list)
    children: dict = defaultdict(list)
    ls, le = local_day_bounds(start, end)
    s, e = day_range(start, end)
    labels = await _labels(db, "event_type")
    async for ev in db[c.EVENTS].find({"is_deleted": {"$ne": True}, "status": {"$ne": "cancelled"},
                                       "start_at": {"$gte": ls, "$lt": le}, **NOT_REJECTED},
                                      {"title": 1, "event_type": 1, "start_at": 1, "attendance": 1, "child_attendance": 1}):
        item = {"date": ev["start_at"].astimezone(local_tz()).date(), "kind": "event",
                "text": ev.get("title") or labels.get(ev["event_type"], ev["event_type"])}
        for a in ev.get("attendance") or []:
            if a.get("present"):
                girls[a["girl_id"]].append(item)
        for a in ev.get("child_attendance") or []:
            if a.get("present"):
                children[str(a.get("member_id"))].append(item)
    visited = set()
    async for hv in db[c.HOME_VISITS].find({"status": "completed", "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED},
                                           {"visit_date": 1, "girl_ids": 1}):
        d = hv["visit_date"].date()
        for gid in hv.get("girl_ids") or []:
            visited.add((gid, d))
            girls[gid].append({"date": d, "kind": "visit", "text": "Home visit"})
    async for r in db[c.ACTIVITY_REPORTS].find({"report_date": {"$gte": s, "$lt": e}, "home_visit_girl_ids.0": {"$exists": True},
                                                **NOT_REJECTED}, {"report_date": 1, "home_visit_girl_ids": 1}):
        d = r["report_date"].date()
        for gid in r["home_visit_girl_ids"]:
            if (gid, d) not in visited:  # the same visit may also have its own record
                visited.add((gid, d))
                girls[gid].append({"date": d, "kind": "visit", "text": "Home visit"})
    async for h in db[c.HEALTH_RECORDS].find({"recorded_on": {"$gte": s, "$lt": e}}, {"girl_id": 1, "recorded_on": 1}):
        girls[h["girl_id"]].append({"date": h["recorded_on"].date(), "kind": "health", "text": "Health check-up"})
    for items in (*girls.values(), *children.values()):
        items.sort(key=lambda x: x["date"])
    return girls, children


def _member(name: str | None, gender: str, items: list[dict], code: str | None = None, girl_id=None) -> dict:
    return {
        "name": name or code or "Name not recorded", "gender": gender, "code": code,
        "girl_id": str(girl_id) if girl_id else None,
        "events": sum(1 for i in items if i["kind"] == "event"),
        "visits": sum(1 for i in items if i["kind"] == "visit"),
        "activities": [{"date": i["date"], "text": i["text"]} for i in items],
    }


def activity_text(items: list[dict]) -> str:
    return "; ".join(f"{i['date']:%d-%m-%Y} {i['text']}" for i in items)


MEMBER_COLS = [_col("name", "Name"), _col("gender", "Girl / Boy"), _col("events", "Events attended"),
               _col("visits", "Home visits"), _col("activity", "Activities and visits")]


def member_rows(gat: dict) -> list[dict]:
    return [{"name": m["name"], "gender": m["gender"].title(), "events": m["events"], "visits": m["visits"],
             "activity": activity_text(m["activities"])} for m in gat["members"]]


async def drill_down(db, start, end, period, scope):
    """Taluka -> village -> Kishori / Bal Panchayat gat -> girls and boys -> their activities and visits.

    Registered girls are listed under the village they live in, also when their gat belongs to another
    village (that gat then carries its village's name). Bal Panchayat children who are not registered
    girls are listed under the gat's own village.
    """
    villages = scope["villages"]
    vids = [v["_id"] for v in villages]
    vnames = {v["_id"]: v["name"] async for v in db[c.VILLAGES].find({}, {"name": 1})}
    tnames = {t["_id"]: t["name"] async for t in db[c.TALUKAS].find({}, {"name": 1})}
    by_girl, by_child = await _member_activities(db, start, end)
    by_day = await activities_by_day(db, vids, start, end)
    groups = {g["_id"]: g async for g in db[c.GROUPS].find(
        {"is_deleted": {"$ne": True}, "is_active": True, "group_type": {"$in": list(GROUP_TYPE_LABELS)}},
        {"name": 1, "group_type": 1, "village_id": 1, "members": 1})}
    # Bal Panchayat members can be linked to a registered girl from the group's side only.
    linked: dict = defaultdict(set)
    for g in groups.values():
        for m in g.get("members") or []:
            gid = oid_or_none(m["girl_id"]) if m.get("girl_id") else None
            if gid:
                linked[gid].add(g["_id"])

    # (village, gat or None) -> members
    nodes: dict = defaultdict(list)
    for g in groups.values():
        if g.get("village_id") in vnames:
            nodes[(g["village_id"], g["_id"])] = []  # a gat with no members still shows
    girls_in: dict = defaultdict(int)
    known_girls = set()
    async for girl in db[c.GIRLS].find({"is_deleted": {"$ne": True}, "village_id": {"$in": vids}},
                                       {"name": 1, "name_en": 1, "girl_code": 1, "village_id": 1, "group_id": 1,
                                        "bal_panchayat_id": 1}).sort("name", 1):
        known_girls.add(girl["_id"])
        girls_in[girl["village_id"]] += 1
        member = _member(girl.get("name") or girl.get("name_en"), "girl", by_girl.get(girl["_id"], []),
                         girl.get("girl_code"), girl["_id"])
        gats = {x for x in (girl.get("group_id"), girl.get("bal_panchayat_id")) if x in groups} | linked[girl["_id"]]
        for gid in gats or {None}:
            nodes[(girl["village_id"], gid)].append(member)
    registered = known_girls | {g["_id"] async for g in db[c.GIRLS].find(
        {"_id": {"$in": list(linked)}, "is_deleted": {"$ne": True}}, {"_id": 1})}
    boys_in: dict = defaultdict(int)
    for g in groups.values():
        if g["group_type"] != "bal_panchayat":
            continue
        for idx, m in enumerate(g.get("members") or []):
            if m.get("girl_id") and oid_or_none(m["girl_id"]) in registered:
                continue
            gender = m.get("gender") or "boy"
            if gender == "boy":
                boys_in[g["village_id"]] += 1
            else:
                girls_in[g["village_id"]] += 1
            nodes[(g["village_id"], g["_id"])].append(
                _member(m.get("name") or m.get("name_en"), gender, by_child.get(member_id(m) or f"{g['_id']}-{idx}", [])))

    gats_of: dict = defaultdict(list)
    for (vid, gid), members in nodes.items():
        g = groups.get(gid)
        home = g and g.get("village_id")
        name = g["name"] if g else NO_GAT
        if g and home != vid:
            name += f" ({vnames.get(home, '?')})"
        gats_of[vid].append({
            "name": name, "type": g["group_type"] if g else None,
            "type_label": GROUP_TYPE_LABELS[g["group_type"]] if g else "",
            "girls": sum(1 for m in members if m["gender"] == "girl"),
            "boys": sum(1 for m in members if m["gender"] == "boy"),
            "events": sum(m["events"] for m in members), "visits": sum(m["visits"] for m in members),
            "members": members,
        })
    order = {"kishori": 0, "bal_panchayat": 1, None: 2}
    talukas: dict = {}
    for v in villages:
        gats = sorted(gats_of[v["_id"]], key=lambda g: (order[g["type"]], g["name"]))
        days = sorted(d for vid, d in by_day if vid == v["_id"])
        node = {"name": v["name"], "girls": girls_in[v["_id"]], "boys": boys_in[v["_id"]],
                "gats_count": sum(1 for g in gats if g["type"]),
                "activity_count": sum(len(by_day[(v["_id"], d)]) for d in days),
                "activities": [{"date": d, "text": text} for d in days for text in by_day[(v["_id"], d)]], "gats": gats}
        t = talukas.setdefault(v.get("taluka_id"), {"name": tnames.get(v.get("taluka_id")) or "No taluka", "villages": []})
        t["villages"].append(node)
    tree = sorted(talukas.values(), key=lambda t: t["name"])
    for t in tree:
        for k in ("girls", "boys", "gats_count", "activity_count"):
            t[k] = sum(v[k] for v in t["villages"])

    count_cols = [_col("gats_count", "Gats"), _col("girls", "Girls"), _col("boys", "Boys"),
                  _col("activity_count", "Activities and visits")]
    village_rows = [{"taluka": t["name"], "village": v["name"], **{x["key"]: v[x["key"]] for x in count_cols}}
                    for t in tree for v in t["villages"]]
    totals = {x["key"]: sum(r[x["key"]] for r in village_rows) for x in count_cols}
    return {
        "summary": [{"label": "Talukas", "value": len(tree)}, {"label": "Villages", "value": len(villages)},
                    {"label": "Gats", "value": totals["gats_count"]}, {"label": "Girls", "value": totals["girls"]},
                    {"label": "Boys", "value": totals["boys"]},
                    {"label": "Activities and visits", "value": totals["activity_count"]}],
        "sections": [
            {"title": "Talukas", "columns": [_col("name", "Taluka"), _col("villages", "Villages"), *count_cols],
             "rows": [{"name": t["name"], "villages": len(t["villages"]), **{x["key"]: t[x["key"]] for x in count_cols}} for t in tree],
             "totals": {**totals, "villages": len(villages)}},
            {"title": "Villages", "columns": [_col("taluka", "Taluka"), _col("village", "Village"), *count_cols],
             "rows": village_rows, "totals": totals},
            # The same rows as the tree, flat: used for CSV and for templates.
            {"title": "Girls and boys", "in_tree": True, "columns": [
                _col("taluka", "Taluka"), _col("village", "Village"), _col("gat", "Gat"), _col("gat_type", "Gat type"), *MEMBER_COLS],
             "rows": [{"taluka": t["name"], "village": v["name"], "gat": g["name"], "gat_type": g["type_label"], **row}
                      for t in tree for v in t["villages"] for g in v["gats"] for row in member_rows(g)]},
        ],
        "tree": tree,
        "notes": ["Girls are listed under the village they live in. A girl in both a Kishori gat and a Bal Panchayat "
                  "appears under both, and is counted once in the village totals."],
    }
