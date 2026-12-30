"""Activity metrics per volunteer/village/date range.

Used for target progress, volunteer performance and dashboards. Each metric
counts approved-or-pending records (rejected records never count).

Daily activity reports (the digitised Google Form) and structured records
(home visits, events) can describe the same work. To avoid double counting,
report-based counts are only used for days with no structured record of that kind.
"""

import asyncio
from collections import defaultdict
from datetime import date
from typing import Literal

from bson import ObjectId
from pymongo.asynchronous.database import AsyncDatabase

from app.db import collections as c
from app.services.events import local_day_bounds
from app.utils.dates import day_range

NOT_REJECTED = {"approval.status": {"$ne": "rejected"}}


def _village_filter(village_id):
    """A single village id, or a list of villages (a volunteer's villages)."""
    return {"$in": list(village_id)} if isinstance(village_id, (list, tuple, set)) else village_id


def _scope(volunteer_id: ObjectId | None, village_id, vol_field: str = "volunteer_id") -> dict:
    q: dict = {}
    if volunteer_id:
        q[vol_field] = volunteer_id
    if village_id:
        q["village_id"] = _village_filter(village_id)
    return q


async def meeting_event_types(db: AsyncDatabase) -> list[str]:
    return [d["code"] async for d in db[c.LOOKUPS].find({"type": "event_type", "attributes.is_meeting": True})]


# ---- counting rules, shared by the single and the batched versions below

def _visit_count(visits: list[dict], reports: list[dict]) -> int:
    covered = {(v["volunteer_id"], v["visit_date"].date()) for v in visits}
    return len(visits) + sum(r.get("home_visits_count") or 0 for r in reports
                             if (r["volunteer_id"], r["report_date"].date()) not in covered)


def _meeting_count(meetings: list[dict], reports: list[dict]) -> int:
    covered = {(m.get("responsible_volunteer_id"), m["start_at"].date()) for m in meetings}
    return len(meetings) + sum(len(r.get("group_ids") or []) for r in reports
                               if (r["volunteer_id"], r["report_date"].date()) not in covered)


def _girl_ids(visits: list[dict], reports: list[dict], events: list[dict]) -> set:
    ids: set = set()
    for v in visits:
        ids.update(v.get("girl_ids") or [])
    for r in reports:
        ids.update(r.get("home_visit_girl_ids") or [])
    for ev in events:
        ids.update(a["girl_id"] for a in ev.get("attendance", []) if a.get("present"))
    return ids


def _attendance_count(events: list[dict]) -> int:
    return sum(1 for ev in events for a in ev.get("attendance", []) if a.get("present"))


async def home_visits(db, volunteer_id, village_id, start: date, end: date) -> int:
    s, e = day_range(start, end)
    q = {**_scope(volunteer_id, village_id), "status": "completed", "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}
    visits = await db[c.HOME_VISITS].find(q, {"visit_date": 1, "volunteer_id": 1}).to_list()
    rq = {**_scope(volunteer_id, village_id), "report_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}
    reports = await db[c.ACTIVITY_REPORTS].find(
        rq, {"report_date": 1, "volunteer_id": 1, "home_visits_count": 1}).to_list()
    return _visit_count(visits, reports)


async def events_completed(db, volunteer_id, village_id, start, end, event_types: list[str] | None = None) -> list[dict]:
    s, e = local_day_bounds(start, end)
    q = {**_scope(volunteer_id, village_id, "responsible_volunteer_id"), "status": "completed",
         "start_at": {"$gte": s, "$lt": e}, **NOT_REJECTED}
    if event_types is not None:
        q["event_type"] = {"$in": event_types}
    return await db[c.EVENTS].find(q, {"start_at": 1, "responsible_volunteer_id": 1, "attendance": 1,
                                       "event_type": 1, "village_id": 1, "other_participants": 1}).to_list()


async def group_meetings(db, volunteer_id, village_id, start, end) -> int:
    meetings = await events_completed(db, volunteer_id, village_id, start, end, await meeting_event_types(db))
    s, e = day_range(start, end)
    rq = {**_scope(volunteer_id, village_id), "report_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}
    reports = await db[c.ACTIVITY_REPORTS].find(rq, {"report_date": 1, "volunteer_id": 1, "group_ids": 1}).to_list()
    return _meeting_count(meetings, reports)


async def girls_covered_ids(db, volunteer_id, village_id, start, end) -> set:
    s, e = day_range(start, end)
    visits = await db[c.HOME_VISITS].find({**_scope(volunteer_id, village_id), "status": "completed",
                                           "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}, {"girl_ids": 1}).to_list()
    reports = await db[c.ACTIVITY_REPORTS].find({**_scope(volunteer_id, village_id), "report_date": {"$gte": s, "$lt": e},
                                                 **NOT_REJECTED}, {"home_visit_girl_ids": 1}).to_list()
    return _girl_ids(visits, reports, await events_completed(db, volunteer_id, village_id, start, end))


async def follow_ups(db, volunteer_id, village_id, start, end) -> int:
    s, e = day_range(start, end)
    visits = await db[c.HOME_VISITS].count_documents({
        **_scope(volunteer_id, village_id), "status": "completed", "purpose": {"$in": ["follow_up", "case_follow_up"]},
        "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED})
    match: dict = {"timeline.type": "follow_up"}
    if village_id:
        match["village_id"] = _village_filter(village_id)
    elem: dict = {"type": "follow_up", "at": {"$gte": s, "$lt": e}}
    if volunteer_id:
        elem["by"] = volunteer_id
    pipeline = [{"$match": match}, {"$unwind": "$timeline"},
                {"$match": {f"timeline.{k}": v for k, v in elem.items()}}, {"$count": "n"}]
    notes = [d async for d in await db[c.CASES].aggregate(pipeline)]
    return visits + (notes[0]["n"] if notes else 0)


async def case_closures(db, volunteer_id, village_id, start, end) -> int:
    s, e = day_range(start, end)
    q = {**_scope(volunteer_id, village_id, "assigned_to"), "status": {"$in": ["resolved", "closed"]},
         "resolved_at": {"$gte": s, "$lt": e}}
    return await db[c.CASES].count_documents(q)


async def health_screenings(db, volunteer_id, village_id, start, end) -> int:
    s, e = day_range(start, end)
    return await db[c.HEALTH_RECORDS].count_documents(
        {**_scope(volunteer_id, village_id, "recorded_by"), "recorded_on": {"$gte": s, "$lt": e}})


async def activity_reports(db, volunteer_id, village_id, start, end) -> int:
    s, e = day_range(start, end)
    return await db[c.ACTIVITY_REPORTS].count_documents(
        {**_scope(volunteer_id, village_id), "report_date": {"$gte": s, "$lt": e}, **NOT_REJECTED})


async def compute(db: AsyncDatabase, metric: str, volunteer_id, village_id, start: date, end: date) -> int:
    if metric == "home_visits":
        return await home_visits(db, volunteer_id, village_id, start, end)
    if metric == "group_meetings":
        return await group_meetings(db, volunteer_id, village_id, start, end)
    if metric == "events":
        return len(await events_completed(db, volunteer_id, village_id, start, end))
    if metric == "girls_covered":
        return len(await girls_covered_ids(db, volunteer_id, village_id, start, end))
    if metric == "follow_ups":
        return await follow_ups(db, volunteer_id, village_id, start, end)
    if metric == "case_closures":
        return await case_closures(db, volunteer_id, village_id, start, end)
    if metric == "health_screenings":
        return await health_screenings(db, volunteer_id, village_id, start, end)
    if metric == "activity_reports":
        return await activity_reports(db, volunteer_id, village_id, start, end)
    raise ValueError(f"Unknown metric {metric}")


async def activity_summary(db: AsyncDatabase, volunteer_id, village_id, start: date, end: date) -> dict:
    """All headline metrics for one volunteer and/or village."""
    events = await events_completed(db, volunteer_id, village_id, start, end)
    return {
        "home_visits": await home_visits(db, volunteer_id, village_id, start, end),
        "group_meetings": await group_meetings(db, volunteer_id, village_id, start, end),
        "events": len(events),
        "event_attendance": _attendance_count(events),
        "girls_covered": len(await girls_covered_ids(db, volunteer_id, village_id, start, end)),
        "follow_ups": await follow_ups(db, volunteer_id, village_id, start, end),
        "case_closures": await case_closures(db, volunteer_id, village_id, start, end),
        "health_screenings": await health_screenings(db, volunteer_id, village_id, start, end),
        "activity_reports": await activity_reports(db, volunteer_id, village_id, start, end),
    }


# ---- many villages or volunteers at once: a fixed number of queries instead of a dozen for each

By = Literal["village", "volunteer"]


async def count_by(db: AsyncDatabase, coll: str, field: str, ids: list, match: dict | None = None) -> dict:
    """{id: number of documents whose ``field`` is that id}; ids with none are left out."""
    pipeline = [{"$match": {**(match or {}), field: {"$in": ids}}}, {"$group": {"_id": f"${field}", "n": {"$sum": 1}}}]
    return {r["_id"]: r["n"] async for r in await db[coll].aggregate(pipeline)}


def _group(docs: list[dict], field: str) -> dict:
    out: dict = defaultdict(list)
    for d in docs:
        out[d.get(field)].append(d)
    return out


async def _visits_and_reports(db, by: By, ids: list, village_id, start: date, end: date) -> tuple[dict, dict]:
    """Completed visits and daily reports of the period, grouped by village or volunteer."""
    s, e = day_range(start, end)
    field = f"{by}_id"
    scope = {**_scope(None, village_id), field: {"$in": ids}}
    visits, reports = await asyncio.gather(
        db[c.HOME_VISITS].find({**scope, "status": "completed", "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED},
                               {"visit_date": 1, "volunteer_id": 1, "village_id": 1, "girl_ids": 1}).to_list(),
        db[c.ACTIVITY_REPORTS].find({**scope, "report_date": {"$gte": s, "$lt": e}, **NOT_REJECTED},
                                    {"report_date": 1, "volunteer_id": 1, "village_id": 1, "home_visits_count": 1,
                                     "group_ids": 1, "home_visit_girl_ids": 1}).to_list())
    return _group(visits, field), _group(reports, field)


async def home_visits_by(db: AsyncDatabase, by: By, ids: list, start: date, end: date) -> dict:
    """``home_visits`` for each village or volunteer: {id: count}."""
    if not ids:
        return {}
    visits, reports = await _visits_and_reports(db, by, ids, None, start, end)
    return {i: _visit_count(visits.get(i, []), reports.get(i, [])) for i in ids}


async def activity_summaries(db: AsyncDatabase, by: By, ids: list, start: date, end: date, village_id=None) -> dict:
    """``activity_summary`` for each village or volunteer: {id: metrics}.

    ``village_id`` narrows volunteers to their work in that village (or list of villages).
    """
    if not ids:
        return {}
    s, e = day_range(start, end)
    ls, le = local_day_bounds(start, end)
    within = _scope(None, village_id)

    def key(volunteer_field: str) -> str:
        return "village_id" if by == "village" else volunteer_field

    async def case_notes() -> dict:
        match = {"timeline.type": "follow_up", **within}
        elem: dict = {"timeline.type": "follow_up", "timeline.at": {"$gte": s, "$lt": e}}
        (match if by == "village" else elem)[key("timeline.by")] = {"$in": ids}
        pipeline = [{"$match": match}, {"$unwind": "$timeline"}, {"$match": elem},
                    {"$group": {"_id": f"${key('timeline.by')}", "n": {"$sum": 1}}}]
        return {r["_id"]: r["n"] async for r in await db[c.CASES].aggregate(pipeline)}

    ev_key = key("responsible_volunteer_id")
    (visits, reports), events, meeting_types, follow_visits, notes, closures, screenings = await asyncio.gather(
        _visits_and_reports(db, by, ids, village_id, start, end),
        db[c.EVENTS].find({**within, ev_key: {"$in": ids}, "status": "completed", "start_at": {"$gte": ls, "$lt": le},
                           **NOT_REJECTED},
                          {"start_at": 1, "responsible_volunteer_id": 1, "attendance.girl_id": 1, "attendance.present": 1,
                           "event_type": 1, "village_id": 1}).to_list(),
        meeting_event_types(db),
        count_by(db, c.HOME_VISITS, key("volunteer_id"), ids,
                 {**within, "status": "completed", "purpose": {"$in": ["follow_up", "case_follow_up"]},
                  "visit_date": {"$gte": s, "$lt": e}, **NOT_REJECTED}),
        case_notes(),
        count_by(db, c.CASES, key("assigned_to"), ids,
                 {**within, "status": {"$in": ["resolved", "closed"]}, "resolved_at": {"$gte": s, "$lt": e}}),
        count_by(db, c.HEALTH_RECORDS, key("recorded_by"), ids, {**within, "recorded_on": {"$gte": s, "$lt": e}}),
    )
    events_of = _group(events, ev_key)
    out = {}
    for i in ids:
        v, r, ev = visits.get(i, []), reports.get(i, []), events_of.get(i, [])
        out[i] = {
            "home_visits": _visit_count(v, r),
            "group_meetings": _meeting_count([x for x in ev if x.get("event_type") in meeting_types], r),
            "events": len(ev),
            "event_attendance": _attendance_count(ev),
            "girls_covered": len(_girl_ids(v, r, ev)),
            "follow_ups": follow_visits.get(i, 0) + notes.get(i, 0),
            "case_closures": closures.get(i, 0),
            "health_screenings": screenings.get(i, 0),
            "activity_reports": len(r),
        }
    return out


async def activity_totals(db: AsyncDatabase, village_ids: list, start: date, end: date) -> dict:
    """The per-village metrics added up (a girl reached in two villages counts in both)."""
    totals: dict = defaultdict(int)
    for m in (await activity_summaries(db, "village", village_ids, start, end)).values():
        for k, n in m.items():
            totals[k] += n
    return totals
