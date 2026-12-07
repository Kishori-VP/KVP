"""Find and hide test / placeholder data left over from setup and QA.

What it looks at:
  * events whose title is just "test", "test event", "testing" … (soft-deleted, like the Delete button does)
  * contacts named "test" / "testing" / "dummy" (deactivated, like the Delete button does)
  * the placeholder activity types "Activity 1/2/3" that were never renamed and are not used in any
    daily report (hidden: is_active = False; the start-up seeding only inserts missing entries, so they stay hidden)
  * events imported in bulk for July (source = "import"): only LISTED, never changed, unless you pass
    --include-july-imports, because they may be real historical records.

Nothing is changed without --apply:

    python -m app.seed.cleanup_test_data                         # dry run: lists what would change
    python -m app.seed.cleanup_test_data --apply                 # hides test events/contacts and placeholders
    python -m app.seed.cleanup_test_data --apply --include-july-imports

It uses MONGODB_URI from backend/.env, so check which database that points at before using --apply.
"""

import asyncio
import re
import sys
from datetime import UTC, datetime

from pymongo import AsyncMongoClient

from app.core.config import settings
from app.db import collections as c
from app.services import audit
from app.utils.dates import utcnow

TEST_NAME = re.compile(r"^\s*(test(ing)?|dummy|sample)(\s+(event|contact|data|\d+))?\s*$", re.I)
PLACEHOLDER_ACTIVITIES = {"activity_1": "Activity 1", "activity_2": "Activity 2", "activity_3": "Activity 3"}
REASON = "Test data removed by cleanup_test_data"


def _fmt(dt) -> str:
    return dt.strftime("%Y-%m-%d") if isinstance(dt, datetime) else "?"


async def main(apply: bool, include_july: bool) -> None:
    client = AsyncMongoClient(settings.mongodb_uri, tz_aware=True, tzinfo=UTC, serverSelectionTimeoutMS=5000)
    db = client[settings.mongodb_db_name]
    host = settings.mongodb_uri.split("://", 1)[-1].split("@")[-1].split("/")[0].split("?")[0]
    print(f"Database: {settings.mongodb_db_name} on {host}\n")
    now = utcnow()

    # Events with a test title.
    events = [e async for e in db[c.EVENTS].find({"is_deleted": {"$ne": True}}, {"title": 1, "start_at": 1, "status": 1})
              if TEST_NAME.match(e.get("title") or "")]
    print(f"Test events: {len(events)}")
    for e in events:
        print(f"  {e['_id']}  {_fmt(e.get('start_at'))}  {e.get('title')!r}  ({e.get('status')})")

    # Contacts with a test name.
    contacts = [x async for x in db[c.CONTACTS].find({"is_active": {"$ne": False}}, {"name": 1, "mobile": 1})
                if TEST_NAME.match(x.get("name") or "")]
    print(f"\nTest contacts: {len(contacts)}")
    for x in contacts:
        print(f"  {x['_id']}  {x.get('name')!r}")

    # Placeholder activity types still carrying their placeholder label and not used anywhere.
    placeholders = []
    async for lk in db[c.LOOKUPS].find({"type": "activity_type", "code": {"$in": list(PLACEHOLDER_ACTIVITIES)},
                                        "is_active": True}):
        renamed = lk.get("label") != PLACEHOLDER_ACTIVITIES[lk["code"]]
        used = await db[c.ACTIVITY_REPORTS].count_documents({"activities": lk["code"]}, limit=1)
        if renamed or used:
            print(f"  (keeping activity type {lk['code']}: {'renamed to ' + repr(lk.get('label')) if renamed else 'used in reports'})")
            continue
        placeholders.append(lk)
    print(f"\nPlaceholder activity types to hide: {len(placeholders)}")
    for lk in placeholders:
        print(f"  {lk['code']}  {lk.get('label')!r}")

    # Bulk-imported July events: listed for review.
    july = [e async for e in db[c.EVENTS].find({"source": "import", "is_deleted": {"$ne": True}},
                                               {"title": 1, "start_at": 1, "status": 1})
            if isinstance(e.get("start_at"), datetime) and e["start_at"].month == 7]
    print(f"\nImported July events: {len(july)}" + ("" if include_july else "  (listed only; add --include-july-imports to hide them)"))
    for e in july[:50]:
        print(f"  {e['_id']}  {_fmt(e.get('start_at'))}  {e.get('title')!r}")
    if len(july) > 50:
        print(f"  … and {len(july) - 50} more")

    if not apply:
        print("\nDry run only: nothing was changed. Re-run with --apply to make these changes.")
        await client.close()
        return

    hide_events = [e["_id"] for e in events] + ([e["_id"] for e in july] if include_july else [])
    if hide_events:
        await db[c.EVENTS].update_many({"_id": {"$in": hide_events}}, {"$set": {
            "is_deleted": True, "status": "cancelled", "deleted_at": now, "deleted_by": None, "delete_reason": REASON}})
    if contacts:
        await db[c.CONTACTS].update_many({"_id": {"$in": [x["_id"] for x in contacts]}},
                                         {"$set": {"is_active": False, "updated_at": now}})
    if placeholders:
        await db[c.LOOKUPS].update_many({"_id": {"$in": [lk["_id"] for lk in placeholders]}},
                                        {"$set": {"is_active": False, "updated_at": now}})
    await audit.log(db, None, "delete", "master_data", None,
                    f"Test data cleanup: {len(hide_events)} events, {len(contacts)} contacts, "
                    f"{len(placeholders)} placeholder activity types hidden",
                    meta={"events": [str(i) for i in hide_events], "contacts": [str(x["_id"]) for x in contacts],
                          "lookups": [lk["code"] for lk in placeholders]})
    print(f"\nDone: {len(hide_events)} events, {len(contacts)} contacts and {len(placeholders)} activity types hidden.")
    await client.close()


if __name__ == "__main__":
    asyncio.run(main("--apply" in sys.argv, "--include-july-imports" in sys.argv))
