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
  - **Phase 3:** `apps/products` (pre-seeded 4 products, 7 editions with V1 aliases, 6 deployment types, compliance flags) & `apps/customers` (`Reseller`, `Customer` with atomic auto-codes, EN/AR, CSV import/export, soft-archive only)
  - **Phase 4:** `apps/licensing` (multi-currency `Plan`, durations trial→perpetual/custom with V1 type aliases, CSPRNG >=200-bit keys, legacy `SW-` support, salted HMAC-SHA256 digests, show-once plaintext API, immutable `entitlements_snapshot`, Ed25519 `SigningKey` rotation with `kid`)
  - **Phase 5:** `apps/activations` (TradeFlow V1 `POST /v1/activate/` & `POST /v1/verify/` with zero redirects and no `404` on unknown keys, VanFlow adapter `POST /v1/activations`, `/v1/validations`, `/v1/releases`, V2 `/api/v2/activations/`, `SELECT ... FOR UPDATE` row-level concurrency locking, idempotent reactivation, `ConsumedNonce` replay protection, Offline Activation Engine accepting V2/V1/VanFlow JSON with configurable validity window and lease `7/15/30/90/custom/contract` capped at expiry exporting signed `*.lic` / `.vflic` with `kid`)
- **Pending:** Phases 6–10
- **Tests Passed / Failed:** **29 passed / 0 failed** (`pytest`, Django 5.2.20, 0 warnings; Ruff `All checks passed!`)
- **Known Issues:**
  1. Production `/opt/licensehub` schema audit pending operator read-only export (`COMPATIBILITY_REPORT.md` §6).
  2. `TradeFlowERP/apps/licensing/trusted_keys.json` is currently empty (`{"keys": []}`).
  3. Docker CLI is unavailable on this Windows workstation; validate `docker-compose.yml` and multi-connection PostgreSQL 17 `SELECT ... FOR UPDATE` stress test on the Ubuntu 24.04 LTS staging host.
- **Next Phase:** **Phase 6** — `devices` (registry, transfers including TradeFlow transfer JSON upload, deactivations, releases, reinstallation recovery).

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit of `/opt/licensehub`, TradeFlow ERP, VanFlow ERP; compatibility & migration report | **Completed** *(with remote-access note)* | N/A (audit only) | `COMPATIBILITY_REPORT.md`, `DEVELOPMENT_STATUS.md` |
| **2** | Project scaffolding, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery + Beat, `accounts` (7 RBAC roles, TOTP MFA, immutable scrubbed `AuditLog`) | **Completed** | **14 passed / 0 failed** | `config/`, `Dockerfile`, `docker-compose.yml`, `apps/core/`, `apps/accounts/` (`a5ad10d`) |
| **3** | `products` catalog (pre-seeded `tradeflow`, `vanflow`, `gymflow`, `knockout`, editions, deployment types, V1 aliases) & `customers` (auto-ID, EN/AR, reseller, CSV import/export, soft-archive) | **Completed** | **20 passed / 0 failed** | `apps/products/`, `apps/customers/` (`2a42326`) |
| **4** | `licensing` (plans in `SAR`/`INR`/`USD`/`AED`, immutable entitlements snapshot, >=200-bit CSPRNG keys, HMAC-SHA256 digest at rest, show-once plaintext, `SigningKey` rotation with `kid`) | **Completed** | **25 passed / 0 failed** | `apps/licensing/` (`8ba75ad`) |
| **5** | `activations` V1 backward-compatible API (`POST /v1/activate/`, `POST /v1/verify/`), V2 API (`/v2/`), VanFlow adapter, `SELECT ... FOR UPDATE` locking, idempotent reactivation, Offline Activation Engine (`*.lic` / `.vflic`) | **Completed** | **29 passed / 0 failed** | `apps/activations/`, `tests/test_activations.py` |
| **6** | `devices` registry, transfers (including TradeFlow transfer JSON), deactivation, releases, reinstallation recovery | **Pending** | — | Awaiting Phase 5 review & approval |
| **7** | `billing` (manual/bank/cash/online-ready payments, renewals, real MRR/ARR metrics) & `notifications` (Celery Beat `30,15,7,3,1,0` day reminders, EN/AR Email/In-App/WhatsApp templates) | **Pending** | — | — |
| **8** | `diagnostics` (`LIC-001`–`LIC-016` structured error codes, correlation IDs, redacted troubleshooting console) & `portal` (isolated Customer Self-Service Portal at `/portal/`) | **Pending** | — | — |
| **9** | `dashboard` (custom Bootstrap 5 Admin Portal, Chart.js, Light/Dark mode, EN LTR / AR RTL, Sparkwings branding) | **Pending** | — | — |
| **10** | Security hardening, legacy V1 migration command (`import_legacy_v1`), concurrency & compatibility E2E test suite, Nginx staging config, GitHub Actions CI/CD, cutover runbook | **Pending** | — | — |
