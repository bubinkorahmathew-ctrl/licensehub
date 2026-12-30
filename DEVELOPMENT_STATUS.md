# Sparkwings License Hub 2.0 — Development Status

**Last Updated:** 2026-12-30  
**Target Directory:** `/opt/licensehub-v2` (internal port `8801`)  
**Current Workspace:** `d:\My files\New project\LicenseHub`  
**Production System:** `/opt/licensehub` (port `8800`, `https://license.sparkwings.co.in`) — **Untouched**

---

## Summary
- **Completed:**
  - **Phase 1:** Discovery & Compatibility Audit (`COMPATIBILITY_REPORT.md`)
  - **Phase 2:** Django 5.2 LTS scaffolding, isolated Docker Compose (`8801`, PostgreSQL 17, Redis 7, Celery + Beat), `apps/core` (health probes, correlation ID middleware, secret scrubber), `apps/accounts` (Custom User, 7 RBAC roles, encrypted TOTP MFA + replay protection + single-use recovery codes, immutable hash-chained `AuditLog`, strict tenant isolation helper, superuser-only Django Admin), migrations, automated tests & Ruff config
- **Pending:** Phases 3–10
- **Tests Passed / Failed:** **14 passed / 0 failed** (`pytest` with Django 5.2.20, SQLite in-memory test DB; PostgreSQL 17 ready via `TEST_DATABASE_URL`)
- **Known Issues:**
  1. Production `/opt/licensehub` directory and Docker host are not accessible from this Windows workstation; §2 legacy schema mapping uses contract-inferred placeholders (`[TO VERIFY]`) until the operator runs the read-only export commands in `COMPATIBILITY_REPORT.md` §6.
  2. `TradeFlowERP/apps/licensing/trusted_keys.json` is currently empty (`{"keys": []}`).
  3. VanFlow ERP defines a separate envelope/endpoint contract (`vanflow-license/1` with `base64url` and ISO timestamps) distinct from TradeFlow V1 (`hex` payload + Unix int timestamps).
  4. Docker CLI is not installed on this Windows workstation, so `docker-compose.yml` was authored with strict isolation (`licensehub-v2`, port `8801`, volumes `licensehub_v2_pgdata` & `licensehub_v2_redis`, network `licensehub_v2_net`) but not executed locally; validate on Ubuntu 24.04 LTS staging host.
- **Required Config (Before Staging/Cutover):**
  1. Copy `.env.example` → `.env` with strong generated secrets (`DJANGO_SECRET_KEY`, `LICENSE_KEY_HMAC_SECRET`, `MFA_ENCRYPTION_KEY`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD`).
  2. Mount production Ed25519 private key read-only under `./secrets/ed25519_private.pem` (mode `0400`, never committed to Git or baked into images).
  3. Read-only snapshot of `/opt/licensehub` models, migrations, and URL routing for Phase 10 migration command mapping.
  4. Confirmation on whether VanFlow ERP adapter routes (`/v1/activations`, `/v1/validations`, `/v1/releases`) should be included alongside TradeFlow V1 and `/v2/` in Phase 5.
- **Next Phase:** **Phase 3** — `products` catalog (pre-seeded `tradeflow`, `vanflow`, `gymflow`, `knockout`, editions with V1 aliases, deployment types, mandatory compliance features) & `customers` (auto-ID, EN/AR company names, VAT/CR/WhatsApp, reseller assignment, CSV import/export, soft-archive only).

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit of `/opt/licensehub`, TradeFlow ERP, VanFlow ERP; compatibility & migration report | **Completed** *(with remote-access note)* | N/A (audit only) | `COMPATIBILITY_REPORT.md`, `DEVELOPMENT_STATUS.md` |
| **2** | Project scaffolding, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery + Beat, `accounts` (7 RBAC roles, TOTP MFA, immutable scrubbed `AuditLog`) | **Completed** | **14 passed / 0 failed** | `config/`, `Dockerfile`, `docker-compose.yml`, `.env.example`, `apps/core/`, `apps/accounts/`, `apps/accounts/migrations/0001_initial.py`, `tests/` |
| **3** | `products` catalog (pre-seeded `tradeflow`, `vanflow`, `gymflow`, `knockout`, editions, deployment types, V1 aliases) & `customers` (auto-ID, EN/AR, reseller, CSV import/export, soft-archive) | **Pending** | — | Awaiting Phase 2 review & approval |
| **4** | `licensing` (plans in `SAR`/`INR`/`USD`/`AED`, immutable entitlements snapshot, >=192-bit CSPRNG keys with `SW-TF-`/`SW-VF-`/`SW-GP-`/`SW-KO-`, HMAC-SHA256 digest at rest, show-once plaintext, `SigningKey` rotation with `kid`) | **Pending** | — | — |
| **5** | `activations` V1 backward-compatible API (`POST /v1/activate/`, `POST /v1/verify/`), V2 API (`/v2/`), optional VanFlow adapter, PostgreSQL `SELECT ... FOR UPDATE` concurrency locking, idempotent reactivation, Offline Activation Engine (`*.lic`) | **Pending** | — | — |
| **6** | `devices` registry, transfers (including TradeFlow transfer JSON), deactivation, releases, reinstallation recovery | **Pending** | — | — |
| **7** | `billing` (manual/bank/cash/online-ready payments, renewals, real MRR/ARR metrics) & `notifications` (Celery Beat `30,15,7,3,1,0` day reminders, EN/AR Email/In-App/WhatsApp templates) | **Pending** | — | — |
| **8** | `diagnostics` (`LIC-001`–`LIC-016` structured error codes, correlation IDs, redacted troubleshooting console) & `portal` (isolated Customer Self-Service Portal at `/portal/`) | **Pending** | — | — |
| **9** | `dashboard` (custom Bootstrap 5 Admin Portal, Chart.js, Light/Dark mode, EN LTR / AR RTL, Sparkwings branding) | **Pending** | — | — |
| **10** | Security hardening, legacy V1 migration command (`import_legacy_v1`), concurrency & compatibility E2E test suite, Nginx staging config, GitHub Actions CI/CD, cutover runbook | **Pending** | — | — |
