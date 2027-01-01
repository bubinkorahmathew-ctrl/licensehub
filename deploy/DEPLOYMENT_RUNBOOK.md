# Sparkwings License Hub 2.0 — Staging Deployment & Cutover Runbook

> **Critical Safety Rule:** Deploy **exclusively** inside `/opt/licensehub-v2` on internal port `8801`.
> **NEVER** modify, overwrite, stop, or migrate `/opt/licensehub` (port `8800`), Odoo, PostgreSQL, n8n, or existing Caddy/Nginx containers.

## 1. Staging Deployment (Ubuntu 24.04 LTS)
```bash
sudo mkdir -p /opt/licensehub-v2/secrets
sudo chmod 700 /opt/licensehub-v2/secrets
git clone https://github.com/bubinkorahmathew-ctrl/licensehub.git /opt/licensehub-v2
cd /opt/licensehub-v2

cp .env.example .env
# Edit .env with unique random secrets:
#   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
#   python3 -c "import secrets; print(secrets.token_hex(32))"
chmod 600 .env

# Option A (staging fresh key): generate key outside image/DB
#   docker compose run --rm -v /opt/licensehub-v2/secrets:/run/secrets web \
#     python manage.py generate_signing_key --kid sw-ed25519-2026-01 \
#     --output /run/secrets/ed25519_private.pem --activate
# Option B (cutover continuity): copy existing production Ed25519 private key to
#   /opt/licensehub-v2/secrets/ed25519_private.pem (chmod 400, chown 1000:1000)

docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py collectstatic --noinput
docker compose exec web python manage.py createsuperuser
```

## 2. Verify Isolation & Health
```bash
# Confirm port 8800 (/opt/licensehub) and all other containers are untouched
docker ps --format "table {{.Names}}\t{{.Ports}}\t{{.Status}}"

# Verify V2 health on 8801
curl -fsS http://127.0.0.1:8801/health/
curl -fsS http://127.0.0.1:8801/health/ready/
```

## 3. Legacy V1 Read-Only Migration (Dry-Run First!)
```bash
# Export read-only JSONL from /opt/licensehub (never mutate V1 DB!)
docker compose exec web python manage.py import_legacy_v1 --input /run/secrets/v1_export.jsonl --dry-run
docker compose exec web python manage.py import_legacy_v1 --input /run/secrets/v1_export.jsonl
# Immediately shred/remove temporary export file after verification!
```

## 4. Reverse Proxy & Client Cutover Checklist
1. Install `deploy/nginx/licensehub-v2.conf` for staging hostname `license-v2.sparkwings.co.in` first (`nginx -t && systemctl reload nginx`).
2. Add the active Ed25519 public key (`GET /api/v2/licensing/trusted-keys/`) into:
   - TradeFlow ERP: `apps/licensing/trusted_keys.json` (`{"keys": ["<64-hex>"]}`)
   - VanFlow ERP: `core/keys.py` (`{"sw-ed25519-2026-01": "<base64>"}`)
3. Run live activation, 6-hour verify, renewal, transfer, and offline `*.lic` smoke tests against `https://license-v2.sparkwings.co.in`.
4. Only after sign-off, switch upstream port for `license.sparkwings.co.in` from `8800` → `8801` (keeping `/opt/licensehub` running on `8800` for instant rollback).

## 5. Instant Rollback
Point Nginx upstream back to `127.0.0.1:8800` and reload Nginx (`systemctl reload nginx`). Zero data on `/opt/licensehub` was altered.

## 6. Automatic Deployment
`licensehub-deploy.timer` checks `main` every 2 minutes and deploys a new commit once its CI run has
passed. The server pulls; GitHub holds no credentials for it. Install or update it on the server with:
```bash
cd /opt/licensehub-v2/deploy
install -m 755 scripts/deploy.sh /usr/local/sbin/licensehub-deploy
install -m 755 scripts/auto_deploy.sh /usr/local/sbin/licensehub-auto-deploy
install -m 644 systemd/licensehub-deploy.* /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now licensehub-deploy.timer
```
- **Logs:** `journalctl -u licensehub-deploy`
- **Pause / resume:** `systemctl stop licensehub-deploy.timer` / `systemctl start licensehub-deploy.timer`
- **Retry a failed deployment:** `rm /var/lib/licensehub-deploy/failed` (a failed commit is not retried by itself)
- Database backups made before each deployment are in `/var/backups/licensehub-v2`.

## 7. Two-Step Sign-In
Admin roles set up an authenticator app at their first sign-in, and enter a code at every later one.
If someone loses both their phone and their recovery codes, remove the old authenticator with:
```bash
cd /opt/licensehub-v2 && docker compose exec web python manage.py reset_mfa user@example.com
```
