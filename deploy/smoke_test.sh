#!/usr/bin/env bash
# Live-server smoke test. Run on the production server, from the repository folder, after
#   docker compose -f docker-compose.prod.yml -f docker-compose.https.yml up -d --build
#
#   bash deploy/smoke_test.sh gst.example.com you@example.com [existing-user@example.com]
#
#   1st argument: the public domain (DOMAIN in .env)
#   2nd argument: a mailbox you can read; a test email is sent to it through the app's SMTP settings
#   3rd argument (optional): the email of an existing account; a real password-reset email is
#                 requested for it (the link expires unused; nothing else changes)
#
# Prints PASS / FAIL / WARN per check and exits non-zero if anything failed. It never prints
# SECRET_KEY, database or SMTP passwords. See docs/PRE_LAUNCH_CHECKLIST.md.
set -u

DOMAIN="${1:-}"
TEST_TO="${2:-}"
RESET_FOR="${3:-}"
if [ -z "$DOMAIN" ] || [ -z "$TEST_TO" ]; then
  echo "Usage: bash deploy/smoke_test.sh <domain> <mailbox-to-receive-test-email> [existing-account-email]"
  exit 2
fi

cd "$(dirname "$0")/.." || exit 2
COMPOSE="docker compose -f docker-compose.prod.yml -f docker-compose.https.yml"
EXPECTED_VERSION="$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' backend/app/config.py)"
URL="https://$DOMAIN"
FAILS=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; FAILS=$((FAILS + 1)); }
warn() { echo "WARN  $*"; }
section() { echo; echo "── $* ──"; }

for tool in curl openssl docker; do
  command -v "$tool" >/dev/null || { echo "Missing tool: $tool"; exit 2; }
done

section "Containers"
for svc in postgres backend frontend retention db-backup caddy; do
  state="$($COMPOSE ps --format '{{.Service}} {{.State}} {{.Health}}' 2>/dev/null | awk -v s="$svc" '$1==s {print $2, $3}')"
  case "$state" in
    "running healthy"|"running ") pass "$svc: $state" ;;
    "running starting") warn "$svc: still starting; re-run in a minute" ;;
    *) fail "$svc: ${state:-not found}" ;;
  esac
done

section "DNS"
resolved="$(getent ahosts "$DOMAIN" | awk '{print $1}' | sort -u | tr '\n' ' ')"
if [ -n "$resolved" ]; then
  pass "$DOMAIN resolves to: $resolved(should be this server's public IP)"
else
  fail "$DOMAIN does not resolve; add an A record pointing at this server"
fi

section "Certificate and HTTPS chain"
# Full verification against the system trust store, including the host name; no -k / -insecure anywhere.
# (Without -verify_return_error, so the certificate is still printed when verification fails.)
s_client_out="$(echo | timeout 20 openssl s_client -connect "$DOMAIN:443" -servername "$DOMAIN" -verify_hostname "$DOMAIN" -showcerts 2>&1)"
if echo "$s_client_out" | grep -q "Verify return code: 0 (ok)"; then
  pass "certificate chain verifies against the system trust store"
else
  fail "certificate chain does not verify ($(echo "$s_client_out" | grep -m1 'Verify return code' | sed 's/^ *//')); the checks over HTTPS below will fail too"
fi
cert="$(echo "$s_client_out" | openssl x509 2>/dev/null)"
if [ -n "$cert" ]; then
  issuer="$(echo "$cert" | openssl x509 -noout -issuer)"
  subject_ok="$(echo "$cert" | openssl x509 -noout -checkhost "$DOMAIN" 2>/dev/null)"
  echo "      $issuer"
  echo "      $(echo "$cert" | openssl x509 -noout -enddate)"
  if echo "$issuer" | grep -qiE "Let's Encrypt|ZeroSSL"; then
    pass "issued by a public ACME CA (Let's Encrypt or ZeroSSL)"
  elif echo "$issuer" | grep -qi "Caddy Local Authority"; then
    fail "Caddy's local test certificate is in use; DOMAIN must be the public name, and ports 80/443 open"
  else
    warn "issuer is not Let's Encrypt or ZeroSSL; check this is intended"
  fi
  if echo "$subject_ok" | grep -q "does match"; then pass "certificate is for $DOMAIN"; else fail "certificate is not for $DOMAIN"; fi
  if echo "$cert" | openssl x509 -noout -checkend $((14 * 86400)) >/dev/null; then
    pass "certificate valid for at least 14 more days"
  else
    fail "certificate expires within 14 days (Caddy should renew automatically; check: $COMPOSE logs caddy)"
  fi
else
  fail "no certificate received on port 443"
fi
tls_ver="$(echo "$s_client_out" | sed -n 's/^ *Protocol *: *//p' | head -1)"
[ -n "$tls_ver" ] && echo "      protocol: $tls_ver"

section "HTTP, headers and health"
code_loc="$(curl -s -o /dev/null -w '%{http_code} %{redirect_url}' "http://$DOMAIN/" --max-time 15)"
case "$code_loc" in
  30[178]\ https://*) pass "HTTP redirects to HTTPS ($code_loc)" ;;
  *) fail "HTTP does not redirect to HTTPS (got: $code_loc)" ;;
esac
headers="$(curl -sS -D - -o /dev/null "$URL/" --max-time 15 2>&1)"
for h in strict-transport-security content-security-policy x-frame-options x-content-type-options referrer-policy; do
  if echo "$headers" | grep -qi "^$h:"; then pass "header $h"; else fail "header $h missing"; fi
done
health="$(curl -sS "$URL/api/health" --max-time 15 2>&1)"
if echo "$health" | grep -q "\"version\":\"$EXPECTED_VERSION\""; then
  pass "/api/health reports version $EXPECTED_VERSION"
else
  fail "/api/health: expected version $EXPECTED_VERSION, got: $health"
fi
ready="$(curl -s -o /dev/null -w '%{http_code}' "$URL/api/health/ready" --max-time 15)"
[ "$ready" = "200" ] && pass "/api/health/ready 200 (database reachable)" || fail "/api/health/ready returned $ready"
docs="$(curl -s -o /dev/null -w '%{http_code}' "$URL/api/docs" --max-time 15)"
[ "$docs" = "404" ] && pass "/api/docs hidden (404)" || fail "/api/docs returned $docs (production should hide it)"
me="$(curl -s -o /dev/null -w '%{http_code}' "$URL/api/auth/me" --max-time 15)"
[ "$me" = "401" ] && pass "API needs sign-in (401)" || fail "/api/auth/me without sign-in returned $me"

section "Email (SMTP)"
email_cfg="$($COMPOSE exec -T backend python -c "
from app.config import settings as s
print(s.email_backend, s.SMTP_HOST or '-', s.SMTP_PORT, s.SMTP_SECURITY, s.EMAIL_FROM, s.APP_BASE_URL or '-', sep='|')
" 2>&1 | tail -1)"
IFS='|' read -r backend host port security from base <<<"$email_cfg"
echo "      backend=$backend host=$host port=$port security=$security"
echo "      from=$from  links=$base"
[ "$backend" = "smtp" ] && pass "SMTP is configured" || fail "emails are not sent (backend=$backend); set SMTP_HOST etc. in .env and recreate the backend"
[ "$base" = "$URL" ] && pass "email links point at $URL" || warn "APP_BASE_URL is '$base'; links in emails should start with $URL"

if [ "$backend" = "smtp" ]; then
  # Same code path the app uses for reset and confirmation emails.
  sent="$($COMPOSE exec -T -e TEST_TO="$TEST_TO" backend python -c "
import asyncio, os
from app.services.email import send_email
ok = asyncio.run(send_email(os.environ['TEST_TO'], 'GST Reconciliation: SMTP test',
    'This is a test email from the pre-launch smoke test. No action is needed.'))
print('SENT' if ok else 'NOT SENT')
" 2>&1 | tail -1)"
  if [ "$sent" = "SENT" ]; then
    pass "SMTP server accepted the test email to $TEST_TO; check that inbox (and spam)"
  else
    fail "test email not sent; see: $COMPOSE logs backend | grep -A20 'Failed to send email'"
  fi

  if [ -n "$RESET_FOR" ]; then
    since="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    code="$(curl -s -o /dev/null -w '%{http_code}' -X POST "$URL/api/auth/forgot-password" \
      -H 'Content-Type: application/json' --data "{\"email\":\"$RESET_FOR\"}" --max-time 15)"
    if [ "$code" != "200" ]; then
      fail "forgot-password returned $code; reset email not requested"
    else
      pass "forgot-password accepted (200)"
      sleep 15
      if $COMPOSE logs backend --since "$since" 2>&1 | grep -q "Failed to send email"; then
        fail "the password-reset email failed; see: $COMPOSE logs backend --since $since"
      else
        pass "no send errors in the backend log; check $RESET_FOR for the reset email and that its link opens $URL"
      fi
    fi
  fi
fi

section "Backups and retention"
latest="$($COMPOSE exec -T db-backup sh -c 'ls -t /backups/*.dump 2>/dev/null | head -1' 2>/dev/null)"
if [ -n "$latest" ]; then
  pass "latest backup: $latest (folder BACKUP_DIR on the server, default ./backups)"
else
  warn "no backup file yet (db-backup writes one on start)"
fi
if $COMPOSE logs retention 2>&1 | grep -qE "Traceback|ERROR"; then
  fail "the retention job logged an error: $COMPOSE logs retention"
else
  pass "retention job ran without errors"
fi

echo
if [ "$FAILS" -eq 0 ]; then
  echo "All checks passed. Confirm the emails arrived, then go through docs/PRE_LAUNCH_CHECKLIST.md."
else
  echo "$FAILS check(s) failed."
fi
exit $((FAILS > 0))
