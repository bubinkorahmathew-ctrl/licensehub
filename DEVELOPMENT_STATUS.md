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
  - **Phase 2:** Django 5.2 LTS scaffolding, isolated Docker Compose (`8801`, PostgreSQL 17, Redis 7, Celery + Beat), `apps/core`, `apps/accounts` (`a5ad10d`)
  - **Phase 3:** `apps/products` & `apps/customers` (`2a42326`)
  - **Phase 4:** `apps/licensing` (`8ba75ad`)
  - **Phase 5:** `apps/activations` (`393c6b9`) — TradeFlow V1, VanFlow adapter, V2 API, row locking, nonce guard, Offline Activation Engine
  - **Phase 6:** `apps/devices` — Device registry auto-synced via post-save signal from `Activation`, atomic release/deactivate freeing seats immediately, `DeviceTransfer` workflow, TradeFlow `make_transfer_file()` JSON import & approval, and reinstallation recovery
- **Pending:** Phases 7–10
- **Tests Passed / Failed:** **31 passed / 0 failed** (`pytest`, Django 5.2.20, 0 warnings; Ruff `All checks passed!`)
- **Known Issues:**
  1. Production `/opt/licensehub` schema audit pending operator read-only export (`COMPATIBILITY_REPORT.md` §6).
  2. `TradeFlowERP/apps/licensing/trusted_keys.json` is currently empty (`{"keys": []}`).
  3. Phase 5 & Phase 6 commits are stored locally; previous `git push` stalled past 45s — run `git push origin main` once network stabilizes.
- **Next Phase:** **Phase 7** — `billing` (manual/bank/cash/online-ready payments, renewals, real DB-backed MRR/ARR metrics, pending renewals) & `notifications` (Celery Beat expiry reminders at `30, 15, 7, 3, 1, 0` days, editable EN/AR Email/In-App/WhatsApp Business API templates).

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit of `/opt/licensehub`, TradeFlow ERP, VanFlow ERP; compatibility & migration report | **Completed** *(with remote-access note)* | N/A (audit only) | `COMPATIBILITY_REPORT.md`, `DEVELOPMENT_STATUS.md` |
| **2** | Project scaffolding, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery + Beat, `accounts` (7 RBAC roles, TOTP MFA, immutable scrubbed `AuditLog`) | **Completed** | **14 passed / 0 failed** | `config/`, `Dockerfile`, `docker-compose.yml`, `apps/core/`, `apps/accounts/` (`a5ad10d`) |
| **3** | `products` catalog (pre-seeded `tradeflow`, `vanflow`, `gymflow`, `knockout`, editions, deployment types, V1 aliases) & `customers` (auto-ID, EN/AR, reseller, CSV import/export, soft-archive) | **Completed** | **20 passed / 0 failed** | `apps/products/`, `apps/customers/` (`2a42326`) |
| **4** | `licensing` (plans in `SAR`/`INR`/`USD`/`AED`, immutable entitlements snapshot, >=200-bit CSPRNG keys, HMAC-SHA256 digest at rest, show-once plaintext, `SigningKey` rotation with `kid`) | **Completed** | **25 passed / 0 failed** | `apps/licensing/` (`8ba75ad`) |
| **5** | `activations` V1 backward-compatible API, V2 API, VanFlow adapter, `SELECT ... FOR UPDATE` locking, idempotent reactivation, Offline Activation Engine | **Completed** | **29 passed / 0 failed** | `apps/activations/` (`393c6b9`, local) |
| **6** | `devices` registry, transfers (including TradeFlow transfer JSON), deactivation, releases, reinstallation recovery | **Completed** | **31 passed / 0 failed** | `apps/devices/`, `tests/test_devices.py` |
| **7** | `billing` (manual/bank/cash/online-ready payments, renewals, real MRR/ARR metrics) & `notifications` (Celery Beat `30,15,7,3,1,0` day reminders, EN/AR Email/In-App/WhatsApp templates) | **Pending** | — | Awaiting Phase 6 review & approval |
| **8** | `diagnostics` (`LIC-001`–`LIC-016` structured error codes, correlation IDs, redacted troubleshooting console) & `portal` (isolated Customer Self-Service Portal at `/portal/`) | **Pending** | — | — |
| **9** | `dashboard` (custom Bootstrap 5 Admin Portal, Chart.js, Light/Dark mode, EN LTR / AR RTL, Sparkwings branding) | **Pending** | — | — |
| **10** | Security hardening, legacy V1 migration command (`import_legacy_v1`), concurrency & compatibility E2E test suite, Nginx staging config, GitHub Actions CI/CD, cutover runbook | **Pending** | — | — |
