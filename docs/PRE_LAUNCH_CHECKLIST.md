# Pre-launch checklist

Run this on the production server straight after the first deployment (`docs/DEPLOYMENT.md`
sections 1–4), and again after each upgrade. It covers what can't be tested before the app
is on its real domain: the public HTTPS certificate, real email delivery and the version
that is actually running.

## 1. Before you start

- [ ] The domain's DNS **A record** points at the server's public IP (`dig +short gst.example.com`).
- [ ] Ports **80 and 443** are open to the internet (cloud firewall / security group *and* the server's own firewall). Caddy needs port 80 to obtain the certificate.
- [ ] `.env` on the server has `ENVIRONMENT=production`, `DOMAIN`, `ALLOWED_ORIGINS=https://<domain>`, `APP_BASE_URL=https://<domain>`, a random `SECRET_KEY` and `POSTGRES_PASSWORD`, and the SMTP settings (below). `.env` is never committed.
- [ ] For Google Workspace / Gmail:

  ```
  SMTP_HOST=smtp.gmail.com
  SMTP_PORT=587
  SMTP_SECURITY=starttls
  SMTP_USERNAME=<the Workspace mailbox, e.g. no-reply@yourfirm.in>
  SMTP_PASSWORD=<a 16-character app password, not the mailbox password>
  EMAIL_FROM=GST Reconciliation <no-reply@yourfirm.in>
  ```

  An app password needs 2-Step Verification on that mailbox (Google Account → Security → App passwords). `EMAIL_FROM` must be that mailbox or an alias of it, or Gmail rewrites the sender.
- [ ] The stack is up:

  ```bash
  docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
  ```

## 2. Run the smoke test

From the repository folder on the server (wait a minute after start-up for the certificate):

```bash
bash deploy/smoke_test.sh gst.example.com you@yourfirm.in admin@yourfirm.in
```

- 1st argument: your domain.
- 2nd: a mailbox you can read; the script sends it a test email through the app's own email code.
- 3rd (optional): an existing account; the script requests a real password-reset email for it. The link simply expires if unused.

It prints `PASS` / `FAIL` / `WARN` per check and exits non-zero on any failure. It never prints passwords or keys.

| Area | What it checks |
|---|---|
| Containers | postgres, backend, frontend, retention, db-backup, caddy running (and healthy where they have a health check) |
| DNS | the domain resolves (compare with the server's public IP) |
| Certificate | chain verifies against the system trust store (`openssl s_client -verify_return_error`, `curl` without `-k`); issuer is Let's Encrypt or ZeroSSL, not Caddy's local test CA; issued for the domain; valid 14+ more days |
| HTTP | `http://` redirects to `https://`; HSTS, CSP, X-Frame-Options, nosniff, Referrer-Policy present |
| Health | `/api/health` reports the version in `backend/app/config.py` (**2.8.1** for this release); `/api/health/ready` 200; `/api/docs` 404; API without sign-in 401 |
| Email | SMTP backend in use (not the console log); links point at `https://<domain>`; test email accepted by Gmail; forgot-password returns 200 and the backend logs no send error |
| Backups / retention | a backup file exists; the retention job has no errors |

## 3. Check by hand

- [ ] **Test email arrived** in the 2nd-argument mailbox (check spam). If it went to spam, set up SPF/DKIM for the domain in the Google Admin console.
- [ ] **Reset email arrived** for the 3rd-argument account, its link opens `https://<domain>/reset-password?...` with a padlock, and setting a new password works. (Each link works once.)
- [ ] Browser: `https://<domain>` shows a padlock; click it → certificate issued by Let's Encrypt (or ZeroSSL) for your domain.
- [ ] Optional external check: [SSL Labs server test](https://www.ssllabs.com/ssltest/) — grade A expected.
- [ ] Sign in as the first Admin, upload a small real month, run matching, download the report.
- [ ] Restore test: follow `docs/DEPLOYMENT.md` → *Restore* with the newest file in `backups/` into a scratch database, once, before relying on backups.
- [ ] Copy `backups/` off the server (another machine or storage bucket) on a schedule.

## 4. If a check fails

| Failure | Usual cause and fix |
|---|---|
| Caddy local certificate / chain doesn't verify | DNS not pointing here yet, or port 80/443 closed. Fix, then `docker compose -f docker-compose.prod.yml -f docker-compose.https.yml restart caddy` and read `... logs caddy`. Let's Encrypt limits repeated failures, so fix the cause before retrying many times. |
| `/api/health` shows an older version | The containers weren't rebuilt: `git pull`, then `up -d --build`. |
| `emails are not sent (backend=console)` | `SMTP_HOST` missing from `.env`; add it and `up -d` (recreates the backend). |
| Test email not sent | `docker compose ... logs backend` shows the SMTP error. `535 Username and Password not accepted`: use an app password, and check `SMTP_USERNAME` is the full address. Timeout: the cloud provider blocks outbound port 587; allow it or ask the provider. |
| Reset email not received but no error | Check spam; check the account is active and its email is spelt as entered. The page always says the same thing, by design. |
