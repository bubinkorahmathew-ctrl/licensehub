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
  - **Phase 5:** `apps/activations` (`393c6b9`)
  - **Phase 6:** `apps/devices` (`c4f6878`)
  - **Phase 7:** `apps/billing` (manual/bank/cash/online-ready `Payment` with atomic `SWP-` receipt codes, `Renewal` extending licenses atomically, real DB-backed MRR/ARR/collections/pending-renewals metrics) & `apps/notifications` (18 pre-seeded editable EN/AR templates across `30, 15, 7, 3, 1, 0` days × Email/In-App/WhatsApp, deduplicated Celery Beat task `dispatch_expiry_reminders`)
- **Pending:** Phases 8–10
- **Tests Passed / Failed:** **34 passed / 0 failed** (`pytest`, Django 5.2.20, 0 warnings; Ruff `All checks passed!`)
- **Next Phase:** **Phase 8** — `diagnostics` (structured error codes `LIC-001`–`LIC-016`, safe customer messages vs internal correlation ID diagnostics, redacted admin troubleshooting console) & `portal` (isolated Customer Self-Service Portal at `/portal/` — own licenses, devices, certificates, offline request uploads, transfer/renewal requests, support).

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit of `/opt/licensehub`, TradeFlow ERP, VanFlow ERP; compatibility & migration report | **Completed** *(with remote-access note)* | N/A (audit only) | `COMPATIBILITY_REPORT.md`, `DEVELOPMENT_STATUS.md` |
| **2** | Project scaffolding, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery + Beat, `accounts` | **Completed** | **14 passed / 0 failed** | `a5ad10d` |
| **3** | `products` catalog (pre-seeded 4 products, 7 editions) & `customers` (auto-ID, EN/AR, CSV I/O, soft-archive) | **Completed** | **20 passed / 0 failed** | `2a42326` |
| **4** | `licensing` (plans, >=200-bit CSPRNG keys, HMAC digests, immutable snapshot, `SigningKey` rotation) | **Completed** | **25 passed / 0 failed** | `8ba75ad` |
| **5** | `activations` V1/V2/VanFlow APIs, row locking, nonce guard, Offline Activation Engine | **Completed** | **29 passed / 0 failed** | `393c6b9` |
| **6** | `devices` registry, auto-sync signal, transfers, TradeFlow JSON import, reinstall recovery | **Completed** | **31 passed / 0 failed** | `c4f6878` |
| **7** | `billing` (payments, renewals, real MRR/ARR) & `notifications` (Celery Beat `30,15,7,3,1,0`d EN/AR Email/In-App/WhatsApp) | **Completed** | **34 passed / 0 failed** | `apps/billing/`, `apps/notifications/` + `0002_seed_templates.py` |
| **8** | `diagnostics` (`LIC-001`–`LIC-016`, correlation IDs) & `portal` (isolated `/portal/` Customer Self-Service) | **Pending** | — | Awaiting Phase 7 review & approval |
| **9** | `dashboard` (Bootstrap 5 Admin Portal, Chart.js, Light/Dark, EN LTR / AR RTL, Sparkwings branding) | **Pending** | — | — |
| **10** | Security hardening, `import_legacy_v1` migration command, E2E concurrency/compat suite, Nginx config, GitHub Actions CI/CD, cutover runbook | **Pending** | — | — |
