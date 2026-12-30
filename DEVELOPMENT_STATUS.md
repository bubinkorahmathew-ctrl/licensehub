# Sparkwings License Hub 2.0 — Development Status

**Last Updated:** 2026-12-30  
**Target Directory:** `/opt/licensehub-v2` (internal port `8801`)  
**Current Workspace:** `d:\My files\New project\LicenseHub`  
**GitHub Repo:** `https://github.com/bubinkorahmathew-ctrl/licensehub.git`  
**Production System:** `/opt/licensehub` (port `8800`, `https://license.sparkwings.co.in`) — **Untouched**

---

## Summary
- **Completed:**
  - **Phase 1:** Discovery & Compatibility Audit (`COMPATIBILITY_REPORT.md`)
  - **Phase 2:** Django 5.2 LTS scaffolding, isolated Docker Compose (`8801`, PostgreSQL 17, Redis 7, Celery + Beat), `apps/core`, `apps/accounts` (7 RBAC roles, encrypted TOTP MFA, immutable hash-chained `AuditLog`)
  - **Phase 3:** `apps/products` (pre-seeded via data migration: `tradeflow`, `vanflow`, `gymflow`, `knockout`, 7 editions with V1 aliases, 6 deployment types, mandatory compliance flags, soft-archive) & `apps/customers` (`Reseller`, `Customer` with atomic auto-codes `SWR-`/`SWC-`, EN/AR fields, VAT/CR/WhatsApp, tenant isolation, CSV import/export with formula-injection protection & dry-run mode, soft-archive only / hard delete blocked)
- **Pending:** Phases 4–10
- **Tests Passed / Failed:** **20 passed / 0 failed** (`pytest`, Django 5.2.20, 0 warnings; Ruff `All checks passed!`)
- **Known Issues:**
  1. Production `/opt/licensehub` directory and Docker host are not accessible from this Windows workstation; §2 legacy schema mapping uses contract-inferred placeholders (`[TO VERIFY]`) until the operator runs the read-only export commands in `COMPATIBILITY_REPORT.md` §6.
  2. `TradeFlowERP/apps/licensing/trusted_keys.json` is currently empty (`{"keys": []}`).
  3. VanFlow ERP defines a separate envelope/endpoint contract (`vanflow-license/1` with `base64url` and ISO timestamps) distinct from TradeFlow V1 (`hex` payload + Unix int timestamps).
  4. Docker CLI is unavailable on this Windows workstation; verify `docker-compose.yml` on the Ubuntu 24.04 LTS staging host.
- **Next Phase:** **Phase 4** — `licensing` (plans in `SAR`/`INR`/`USD`/`AED`, durations from trial through multi-year/perpetual/custom, immutable entitlements snapshot per license, CSPRNG activation keys >=192 bits with `SW-TF-`/`SW-VF-`/`SW-GP-`/`SW-KO-`, legacy `SW-` support, salted HMAC-SHA256 digest at rest, show-once plaintext generation, Ed25519 `SigningKey` registry with `kid` rotation).

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit of `/opt/licensehub`, TradeFlow ERP, VanFlow ERP; compatibility & migration report | **Completed** *(with remote-access note)* | N/A (audit only) | `COMPATIBILITY_REPORT.md`, `DEVELOPMENT_STATUS.md` |
| **2** | Project scaffolding, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery + Beat, `accounts` (7 RBAC roles, TOTP MFA, immutable scrubbed `AuditLog`) | **Completed** | **14 passed / 0 failed** | `config/`, `Dockerfile`, `docker-compose.yml`, `apps/core/`, `apps/accounts/` (`a5ad10d`) |
| **3** | `products` catalog (pre-seeded `tradeflow`, `vanflow`, `gymflow`, `knockout`, editions, deployment types, V1 aliases) & `customers` (auto-ID, EN/AR, reseller, CSV import/export, soft-archive) | **Completed** | **20 passed / 0 failed** | `apps/products/` + `0002_seed_catalog.py`, `apps/customers/`, `tests/test_{products,customers}.py` |
| **4** | `licensing` (plans in `SAR`/`INR`/`USD`/`AED`, immutable entitlements snapshot, >=192-bit CSPRNG keys, HMAC-SHA256 digest at rest, show-once plaintext, `SigningKey` rotation with `kid`) | **Pending** | — | Awaiting Phase 3 review & approval |
| **5** | `activations` V1 backward-compatible API (`POST /v1/activate/`, `POST /v1/verify/`), V2 API (`/v2/`), optional VanFlow adapter, PostgreSQL `SELECT ... FOR UPDATE` concurrency locking, idempotent reactivation, Offline Activation Engine (`*.lic`) | **Pending** | — | — |
| **6** | `devices` registry, transfers (including TradeFlow transfer JSON), deactivation, releases, reinstallation recovery | **Pending** | — | — |
| **7** | `billing` (manual/bank/cash/online-ready payments, renewals, real MRR/ARR metrics) & `notifications` (Celery Beat `30,15,7,3,1,0` day reminders, EN/AR Email/In-App/WhatsApp templates) | **Pending** | — | — |
| **8** | `diagnostics` (`LIC-001`–`LIC-016` structured error codes, correlation IDs, redacted troubleshooting console) & `portal` (isolated Customer Self-Service Portal at `/portal/`) | **Pending** | — | — |
| **9** | `dashboard` (custom Bootstrap 5 Admin Portal, Chart.js, Light/Dark mode, EN LTR / AR RTL, Sparkwings branding) | **Pending** | — | — |
| **10** | Security hardening, legacy V1 migration command (`import_legacy_v1`), concurrency & compatibility E2E test suite, Nginx staging config, GitHub Actions CI/CD, cutover runbook | **Pending** | — | — |
