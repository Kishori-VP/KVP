"""Batched metrics give the same numbers as the one-at-a-time versions, and Ask AI's totals skip deleted records."""
import asyncio
import random
from datetime import UTC, date, datetime, timedelta

from bson import ObjectId
from pymongo import AsyncMongoClient

from app.api.routes import ai
from app.core.config import settings
from app.services import metrics

DB_NAME = "kishori_vikas_metrics_test"


def _run(scenario):
    async def go():
        client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
        await client.drop_database(DB_NAME)
        try:
            await scenario(client[DB_NAME])
        finally:
            await client.drop_database(DB_NAME)
            await client.close()

    asyncio.run(go())


def test_batched_summaries_match_single_ones():
    rnd = random.Random(7)
    villages, volunteers = [ObjectId() for _ in range(5)], [ObjectId() for _ in range(4)]
    girls = [ObjectId() for _ in range(25)]

    def moment():
        return datetime(2026, 10, 1, tzinfo=UTC) + timedelta(days=rnd.randint(0, 75), hours=rnd.choice([0, 3, 12, 19, 23]))

    def some(n):
        return rnd.sample(girls, rnd.randint(0, n))

    def approval():
        return {"status": rnd.choice(["approved", "pending", "rejected"])}

    async def scenario(db):
        await db.lookups.insert_many([
            {"type": "event_type", "code": "meeting", "attributes": {"is_meeting": True}},
            {"type": "event_type", "code": "camp", "attributes": {}}])
        await db.home_visits.insert_many([{
            "village_id": rnd.choice(villages), "volunteer_id": rnd.choice(volunteers),
            "status": rnd.choice(["completed", "planned"]), "purpose": rnd.choice(["follow_up", "case_follow_up", "routine"]),
            "visit_date": moment().replace(hour=0), "girl_ids": some(3), "approval": approval()} for _ in range(150)])
        await db.activity_reports.insert_many([{
            "village_id": rnd.choice(villages), "volunteer_id": rnd.choice(volunteers),
            "report_date": moment().replace(hour=0), "home_visits_count": rnd.choice([None, 0, 2, 5]),
            "group_ids": some(3), "home_visit_girl_ids": some(3), "approval": approval()} for _ in range(150)])
        await db.events.insert_many([{
            "village_id": rnd.choice(villages), "responsible_volunteer_id": rnd.choice([*volunteers, None]),
            "status": rnd.choice(["completed", "scheduled"]), "event_type": rnd.choice(["meeting", "camp"]),
            "start_at": moment(), "approval": approval(),
            "attendance": [{"girl_id": g, "present": rnd.random() < 0.5} for g in some(8)]} for _ in range(150)])
        await db.cases.insert_many([{
            "village_id": rnd.choice(villages), "assigned_to": rnd.choice([*volunteers, None]),
            "status": rnd.choice(["resolved", "closed", "open"]), "resolved_at": moment(),
            "timeline": [{"type": rnd.choice(["follow_up", "note"]), "at": moment(), "by": rnd.choice(volunteers)}
                         for _ in range(rnd.randint(0, 5))]} for _ in range(120)])
        await db.health_records.insert_many([{
            "village_id": rnd.choice(villages), "recorded_by": rnd.choice(volunteers),
            "recorded_on": moment().replace(hour=0)} for _ in range(120)])

        start, end = date(2026, 10, 10), date(2026, 11, 20)
        by_village = await metrics.activity_summaries(db, "village", villages, start, end)
        visits = await metrics.home_visits_by(db, "village", villages, start, end)
        for v in villages:
            assert by_village[v] == await metrics.activity_summary(db, None, v, start, end)
            assert visits[v] == by_village[v]["home_visits"]
        assert all(sum(m[k] for m in by_village.values()) for k in by_village[villages[0]])  # every metric was exercised
        for scope in (None, villages[0], villages[:3]):
            by_volunteer = await metrics.activity_summaries(db, "volunteer", volunteers, start, end, village_id=scope)
            for u in volunteers:
                assert by_volunteer[u] == await metrics.activity_summary(db, u, scope, start, end)
        assert await metrics.activity_summaries(db, "village", [], start, end) == {}

    _run(scenario)


def test_ask_ai_totals_leave_out_deleted_girls():
    async def scenario(db):
        village = ObjectId()
        await db.villages.insert_one({"_id": village, "name": "Palam"})
        await db.girls.insert_many([{"village_id": village}, {"village_id": village, "is_deleted": False},
                                    {"village_id": village, "is_deleted": True}])
        text = await ai._get_live_database_census(db, force_refresh=True)
        ai._census_cache.update(text="", timestamp=0.0)
        assert "Beneficiaries: 2\n" in text and "Palam — 2 girls enrolled" in text

    _run(scenario)
