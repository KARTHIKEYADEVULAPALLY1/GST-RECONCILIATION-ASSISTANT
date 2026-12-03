"""Daily data-retention job.

1. Deletes used or expired password-reset and email-confirmation link records older than
   AUTH_TOKEN_KEEP_DAYS (default 30), for every firm. These links are spent and of no use.
2. For every active firm that has turned on *automatic deletion* (Data retention page):
   - deletes reconciliation sessions past their retention period (never those on legal hold);
   - removes the details of former users past the firm's user retention period.
   Each deletion and removal writes an audit entry.

    python scripts/retention_job.py --dry-run   # list what would be deleted, change nothing
    python scripts/retention_job.py             # delete
    python scripts/retention_job.py --every-hours 24   # keep running: delete now, then daily

In docker-compose.prod.yml the "retention" service runs this once a day. See docs/DEPLOYMENT.md.
"""

import argparse
import asyncio
from datetime import datetime, timezone
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.config import settings  # noqa: E402
from app.database import AsyncSessionLocal, engine  # noqa: E402
from app.routers.retention import today_ist  # noqa: E402
from app.services.retention import run_automatic_deletion  # noqa: E402
from app.services.user_retention import purge_spent_links, run_user_anonymisation  # noqa: E402


async def main(dry_run: bool) -> int:
    today = today_ist()
    try:
        async with AsyncSessionLocal() as db:
            links = await purge_spent_links(db, datetime.now(timezone.utc), settings.AUTH_TOKEN_KEEP_DAYS, dry_run=dry_run)
            runs = await run_automatic_deletion(db, today, dry_run=dry_run)
            user_runs = {r.tenant_id: r for r in await run_user_anonymisation(db, today, dry_run=dry_run)}
    finally:
        await engine.dispose()  # each run has its own event loop; don't keep pooled connections
    verb = "Would delete" if dry_run else "Deleted"
    print(f"Retention job {today.isoformat()}{' (dry run: nothing changed)' if dry_run else ''}")
    print(f"Email-link records used or expired over {settings.AUTH_TOKEN_KEEP_DAYS} days ago: {verb.lower()} {links}")
    if not runs:
        print("No firm has automatic deletion turned on.")
    for run in runs:
        s = run.summary
        print(f"- {run.tenant_name}: {verb.lower()} {s.sessions} session(s), {s.records} record(s)"
              + (f"; {run.skipped_on_hold} kept on legal hold" if run.skipped_on_hold else ""))
        for entry in s.deleted:
            rows = entry["pr_records"] + entry["gstr2b_records"] + entry["match_results"]
            print(f"    {verb} {entry['client_name']} {entry['period']} (expired {entry['expiry_date']}, {rows} records)")
            print(f"      {entry['expiry_basis']}")
        users = user_runs[run.tenant_id].anonymised if run.tenant_id in user_runs else []
        print(f"  {'Would remove' if dry_run else 'Removed'} the details of {len(users)} former user(s)")
        for u in users:
            who = f"{u['full_name']} <{u['email']}>" if dry_run else f"user {u['user_id']} ({u['role']})"
            print(f"    {who}, kept until {u['remove_after']}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="only list what would be deleted")
    parser.add_argument("--every-hours", type=float, default=0, help="repeat every N hours (0 = run once)")
    args = parser.parse_args()
    if args.every_hours <= 0:
        sys.exit(asyncio.run(main(args.dry_run)))
    while True:
        try:
            asyncio.run(main(args.dry_run))
        except Exception as err:  # keep the schedule alive; the next run retries
            print(f"Retention job failed: {err!r}", file=sys.stderr, flush=True)
        sys.stdout.flush()
        time.sleep(args.every_hours * 3600)
