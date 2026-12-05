# Deployment guide

This guide puts the GST Reconciliation Assistant on one server with HTTPS, email, daily backups and (optionally) error monitoring. Each step says how to check it worked.

You need:

- a Linux server (2 vCPU and 4 GB RAM is enough for a small firm) with Docker Engine and the Compose plugin (v2.24 or later), or Docker Desktop on Windows;
- a domain name, e.g. `gst.your-firm.in`, whose DNS **A** record points at the server's public IP;
- ports **80** and **443** open to the internet (Caddy needs both to get a certificate);
- an SMTP account for sending email (your email provider, or a sending service such as Amazon SES, SendGrid, Brevo, Postmark or Zoho ZeptoMail).

Commands are shown for Linux (bash). On Windows, run the same `docker compose` commands in PowerShell from the project folder.

## 1. Configure

```bash
cp .env.example .env
```

Edit `.env` and set at least:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `SECRET_KEY` | output of `python -c "import secrets; print(secrets.token_hex(32))"` |
| `POSTGRES_PASSWORD` | output of `python -c "import secrets; print(secrets.token_hex(24))"` |
| `DOMAIN` | `gst.your-firm.in` |
| `ALLOWED_ORIGINS` | `https://gst.your-firm.in` |
| `APP_BASE_URL` | `https://gst.your-firm.in` (used in email links) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_SECURITY`, `EMAIL_FROM` | from your email provider (see section 4) |

Keep `.env` private: it holds the database password, the signing key and the SMTP password. It is listed in `.gitignore`; never commit it or paste it into chat or tickets.

The API refuses to start in production with unsafe settings (placeholder `SECRET_KEY`, default database password, `DEBUG=true`, wildcard CORS). If the backend container keeps restarting, `docker compose ... logs backend` says which setting is wrong.

## 2. Start with HTTPS

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
```

This starts PostgreSQL, the API, nginx (the web app), the backup service and **Caddy**. Caddy gets a free certificate for `DOMAIN` from Let's Encrypt (or ZeroSSL), renews it automatically, redirects HTTP to HTTPS and sends the HSTS header. Certificates are kept in the `gst_caddy_data` volume, so restarts don't request new ones.

Check:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml ps
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml logs caddy
```

All services should be `running` (backend and postgres `healthy`), and the Caddy log should show `certificate obtained successfully`. Then open `https://gst.your-firm.in`.

If the certificate fails, the usual causes are DNS not yet pointing at the server, or port 80/443 blocked by a firewall or cloud security group.

**Without a domain** (an office server reached by IP on the local network), leave out the HTTPS file:

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

nginx is then published on `HTTP_PORT` (default 80) over plain HTTP. Only do this on a trusted network, and set `ALLOWED_ORIGINS` / `APP_BASE_URL` to the address people type, e.g. `http://192.168.1.20`.

> Tip: to avoid typing both `-f` options every time, add `COMPOSE_FILE=docker-compose.prod.yml:docker-compose.https.yml` to `.env` (on Windows use `;` instead of `:`). The rest of this guide writes the commands out in full.

## 3. Create the first firm and administrator

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec \
  -e SEED_TENANT_NAME="Your Firm" -e SEED_ADMIN_EMAIL=you@your-firm.in \
  backend python scripts/seed.py
```

It prints a generated admin password **once**. Sign in, then change it (key icon, bottom left). Add staff from the **Team** page; people added there count as having a confirmed email.

Sign-up (*Create account*) is off in production. Turn it on with `ALLOW_TENANT_SELF_REGISTRATION=true` only if other firms should be able to register themselves.

## 4. Email

Email is used for password-reset links and for confirming the address of people who sign up.

| Setting | Typical value |
|---|---|
| `SMTP_HOST` | your provider's SMTP server |
| `SMTP_PORT` | `587` with `SMTP_SECURITY=starttls` (most providers), or `465` with `SMTP_SECURITY=ssl` |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | the SMTP credentials (often an app password or API key, not your mailbox password) |
| `EMAIL_FROM` | e.g. `GST Reconciliation <no-reply@your-firm.in>`: the address must be allowed by the provider |

When `SMTP_HOST` is empty, emails are written to the backend log instead of being sent (useful while testing: `docker compose ... logs backend`). To stop reset emails going to spam, set up SPF and DKIM for the sending domain as your provider describes.

Check: on the sign-in page choose **Forgot password?**, enter your email and confirm the message arrives. A failed send is logged as `Failed to send email to ...` in the backend log; the person asking always sees the same neutral reply, so the page never reveals whether an account exists.

How the account emails behave:

- A reset link works **once**, for **60 minutes** (`PASSWORD_RESET_TOKEN_MINUTES`); asking again replaces the earlier link. Requests are limited to 5 per hour per IP and email (`PASSWORD_RESET_MAX_PER_HOUR`).
- Resetting or changing a password signs the account out on every other device.
- Only a hash of each link is stored in the database.
- People who create an account see a banner until they confirm their email (link valid 48 hours, `EMAIL_VERIFY_TOKEN_HOURS`). They can use the app meanwhile.

## 5. Backups

The `db-backup` service takes a compressed `pg_dump` when it starts and then every 24 hours, into the `backups/` folder next to the compose files, and deletes backups older than 14 days.

| Setting | Default | Meaning |
|---|---|---|
| `BACKUP_DIR` | `./backups` | where backup files go on the server |
| `BACKUP_KEEP_DAYS` | `14` | how long to keep them |
| `BACKUP_INTERVAL_HOURS` | `24` | time between backups |

Check:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml logs db-backup
ls -lh backups/
```

Take a backup now (for example before an upgrade):

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec db-backup sh /backup.sh once
```

**Keep a copy off the server.** A backup on the same disk does not survive the loss of that disk or server. Copy `backups/` regularly to other storage, for example with `rclone` or `aws s3 sync` from a daily cron job (Linux), or a scheduled task (Windows) copying the folder to a NAS or cloud drive. The files contain all your clients' data: keep the copies encrypted and access-controlled.

### Restore

Restoring replaces the database with the contents of a backup. The commands are the same on Linux and in Windows PowerShell.

1. List the backups and pick one:

   ```bash
   docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec db-backup ls -l /backups
   ```

2. Stop the API so nobody writes during the restore:

   ```bash
   docker compose -f docker-compose.prod.yml -f docker-compose.https.yml stop backend
   ```

3. Restore (replace the file name):

   ```bash
   docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec db-backup pg_restore --clean --if-exists --no-owner -d gst_reconciliation /backups/gst-20261202-020000.dump
   ```

4. Start the API again. It applies any newer migrations on start:

   ```bash
   docker compose -f docker-compose.prod.yml -f docker-compose.https.yml start backend
   ```

To restore a backup copied from elsewhere, put the file in `backups/` first. To rehearse a restore without touching live data, run the same `pg_restore` with `-d` set to a scratch database created with `createdb` in the `db-backup` container. Rehearse it at least once, so you know the backups work before you need them.

## 6. Data retention

Administrators set how long each client's data is kept, place legal holds and delete expired sessions on the **Data retention** page (see `docs/PRIVACY.md` for the rules).

**How expiry is worked out (Section 36 of the CGST Act).** A session is kept for the client's retention months (default 72) from the due date of the annual return for its financial year, taken as 31 December after the year ends. All twelve months of FY 2024-25 (April 2024 to March 2025) therefore expire together, on 31 December 2031. When a legal hold is released, the Administrator enters the date the proceeding was disposed of, and the session is kept until its normal expiry or 12 months after that date, whichever is later. The page shows the calculation for each session.

**Enter extended due dates for early years.** The government extended the annual return due date for several early financial years, so 31 December is too early for them. Before deleting anything from these years, an Administrator should enter the extended date in *Annual return due dates* on the Data retention page (a date can only be moved later, and each change is audited). Published reports of the extensions include:

| Financial year | Statutory date used by default | Reported extended date | Source to check |
|---|---|---|---|
| 2017-18 | 31 Dec 2018 | extended several times into 2019 and beyond; reports differ | CBIC notifications for GSTR-9, FY 2017-18 |
| 2018-19 | 31 Dec 2019 | 31 Dec 2020 (later reports mention 31 Mar 2021) | GST Council press release, 9 Oct 2020 (https://gstcouncil.gov.in/sites/default/files/2024-02/annualreturnpressrelease_09102020.pdf); Business Standard, 24 Oct 2020 |
| 2019-20 | 31 Dec 2020 | 31 Mar 2021 | SCC Online, 1 Mar 2021 (https://www.scconline.com/post/2021/03/01/due-date-for-furnishing-of-gstr-9-and-gstr-9c-for-the-financial-year-2019-20-extended-further-to-31-03-2021/) |
| 2020-21 | 31 Dec 2021 | 28 Feb 2022 | Taxmann (https://www.taxmann.com/post/blog/cbic-extended-due-date-of-gstr-9-and-gstr-9c-for-fy-2020-21-to-february-28th-2022/) |

These are secondary sources and some disagree. Confirm each date against the CBIC notification (https://cbic-gst.gov.in) before entering it, and keep a note of the notification number. Later years have also been extended for some states or taxpayers; enter those dates too if they apply to your clients.

**Former users.** When an Administrator deactivates an account on the Team page, the date is recorded. After the firm's user retention period (default 24 months, set under *Former users* on the Data retention page), the person's name and email are replaced with "Former user", the password stops working and their email-link records are deleted. The account itself stays, so their reviews and sign-offs remain traceable, and it can't be reactivated. An Administrator can also do this earlier from the same page, for example on an erasure request.

**Spent email links.** Password-reset and email-confirmation link records are deleted 30 days after they were used or expired (`AUTH_TOKEN_KEEP_DAYS` in `.env`).

**The daily job.** The `retention` service in `docker-compose.prod.yml` runs `scripts/retention_job.py` once a day (`RETENTION_INTERVAL_HOURS`, default 24). It:

- always deletes spent email-link records (for every firm);
- for firms that turned on **automatic deletion** on the Data retention page, deletes sessions that are past retention and not on legal hold, and removes the details of former users past their retention period, writing one audit entry for each.

Automatic deletion is off for every firm until an Administrator turns it on, so apart from the spent links, running the service changes nothing by itself.

See what the job would delete, without changing anything:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec retention python scripts/retention_job.py --dry-run
```

See what it did:

```bash
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml logs retention
```

**Without Docker** (the backend run directly on a server), schedule the same command once a day from the `backend` folder, with the same `.env`:

- Linux (`crontab -e`): `15 2 * * * cd /opt/gst/backend && /opt/gst/venv/bin/python scripts/retention_job.py >> /var/log/gst-retention.log 2>&1`
- Windows (admin PowerShell): `schtasks /Create /SC DAILY /ST 02:15 /TN "GST retention" /TR "C:\gst\venv\Scripts\python.exe C:\gst\backend\scripts\retention_job.py"`

Deleted sessions and removed user details stay in database backups until those age out (14 days by default), so a mistake can be recovered by a restore within that time.

## 7. Error monitoring (optional)

Set `SENTRY_DSN` in `.env` to a project DSN from [Sentry](https://sentry.io) (hosted, or self-hosted) and restart the backend. Unhandled errors are then reported with their stack trace.

To protect client data, the app never sends request bodies (uploaded files), local variables or user details to Sentry. Performance tracing is off unless you set `SENTRY_TRACES_SAMPLE_RATE` (e.g. `0.1`). If you use hosted Sentry, check where it stores data and include it in your privacy note (see `docs/PRIVACY.md`).

Without Sentry, errors are in the backend log: `docker compose ... logs --since 24h backend`.

## 8. Upgrading

```bash
git pull
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml exec db-backup sh /backup.sh once
docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
```

Database migrations run automatically when the backend starts. Read `CHANGELOG.md` before upgrading.

## 9. Checklist

First run the live-server smoke test (certificate, HTTPS, version, real email); see [`PRE_LAUNCH_CHECKLIST.md`](PRE_LAUNCH_CHECKLIST.md):

```bash
bash deploy/smoke_test.sh gst.example.com you@yourfirm.in admin@yourfirm.in
```

- [ ] `.env` has `ENVIRONMENT=production` and new random `SECRET_KEY` and `POSTGRES_PASSWORD`
- [ ] `https://` opens with a valid certificate; `http://` redirects to it
- [ ] The first admin's generated password has been changed
- [ ] A password-reset email arrives
- [ ] `backups/` gets a new file every day, and copies go off the server
- [ ] A restore has been rehearsed
- [ ] The server's own updates are applied (`unattended-upgrades` on Ubuntu/Debian, or Windows Update)
- [ ] Each client's retention period is set, and periods under assessment or appeal are on legal hold
- [ ] Extended annual return due dates are entered for FY 2017-18 to 2020-21 (and any later year that was extended), checked against the CBIC notifications
- [ ] The user retention period suits your firm (Data retention page, *Former users*)
- [ ] If automatic deletion is on: `--dry-run` lists what you expect
- [ ] `docs/PRIVACY.md` has been completed and reviewed by a lawyer

---

## 10. Cloud deployment (Render + Vercel + Neon PostgreSQL)

When deploying the split architecture (Vercel for the React SPA, Render for the FastAPI container, Neon for managed PostgreSQL):

- **Neon PostgreSQL:** Paste the Neon connection string (`postgresql://...` or `postgresql+asyncpg://...`, with or without `-pooler` and `?sslmode=require`) into `DATABASE_URL`. The backend normalizes the async driver, strips `asyncpg`-incompatible query parameters (`sslmode`, `channel_binding`, `pgbouncer`), enables TLS automatically for `*.neon.tech`, sets `statement_cache_size=0` for `-pooler` endpoints, and recycles pooled connections (`pool_recycle=300`).
- **Render backend:** `backend/Dockerfile` honours `$PORT` automatically. Set `ENVIRONMENT=production`, a strong `SECRET_KEY`, `APP_BASE_URL=https://<your-vercel-app>.vercel.app`, `ALLOWED_ORIGINS=https://<your-vercel-app>.vercel.app` (and optionally `ALLOWED_ORIGIN_REGEX` for preview URLs), and an HTTPS email provider (`BREVO_API_KEY` or `RESEND_API_KEY`, since free/starter cloud runtimes often block outbound SMTP ports 465/587).
- **Vercel frontend:** Set `VITE_API_URL=https://<your-render-service>.onrender.com/api` (or route `/api/*` via rewrites). `frontend/vercel.json` serves `/index.html` for all SPA routes such as `/reset-password` and `/verify-email`.
