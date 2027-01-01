# Sparkwings License Hub 2.0 — Development Status

**Last Updated:** 2027-01-01  
**Target Directory:** `/opt/licensehub-v2` (internal port `8801`)  
**Current Workspace:** `d:\My files\New project\LicenseHub`  
**GitHub Repo:** `https://github.com/bubinkorahmathew-ctrl/licensehub.git`  
**Production System:** `/opt/licensehub` (port `8800`, `https://license.sparkwings.co.in`) — **Untouched**

---

## Summary
- **Completed:** **ALL 10 PHASES (1–10) COMPLETE** + Dashboard UI Forms (`Add Customer`, `Issue License` with show-once key & `Copy Key`, `Suspend`/`Reactivate`/`Rotate Key`, `Offline Activate (*.lic / *.vflic)`)
- **Pending:** Server-side staging deployment & cutover on Ubuntu 24.04 LTS (follow `deploy/DEPLOYMENT_RUNBOOK.md`)
- **Tests Passed / Failed:** **41 passed / 0 failed** (`pytest`, Django 5.2.20, 0 warnings; `makemigrations --check --dry-run`: `No changes detected`; Ruff: `All checks passed!`)
- **Required Before Live Cutover:**
  1. Run the read-only export commands in `COMPATIBILITY_REPORT.md` §6 on the Ubuntu server to export existing `/opt/licensehub` data to JSONL.
  2. Copy `.env.example` → `.env` on `/opt/licensehub-v2` with strong unique random secrets.
  3. Mount existing production Ed25519 private key at `/opt/licensehub-v2/secrets/ed25519_private.pem` (`chmod 400`, never committed to Git).
  4. Add the Ed25519 public key into TradeFlow ERP `apps/licensing/trusted_keys.json` and VanFlow ERP `core/keys.py`.
  5. Test full staging stack (Docker Compose + PostgreSQL 17 + Redis + Celery Beat + Nginx `licensehub-v2.conf`) on port `8801` before switching live DNS/upstream from `8800` → `8801`.

---

## 10-Phase Roadmap & Tracker

| Phase | Scope | Status | Tests Passed / Failed | Key Deliverables / Notes |
|---|---|---|---|---|
| **1** | Read-only audit & compatibility report | **Completed** *(with remote-access note)* | N/A | `COMPATIBILITY_REPORT.md` |
| **2** | Scaffold, Docker Compose (`8801`), PostgreSQL 17, Redis, Celery, `accounts` | **Completed** | **14 passed / 0 failed** | `a5ad10d` |
| **3** | `products` (4 pre-seeded products) & `customers` (auto-ID, EN/AR, CSV I/O, soft-archive) | **Completed** | **20 passed / 0 failed** | `2a42326` |
| **4** | `licensing` (plans, CSPRNG keys, HMAC digests, immutable snapshot, `SigningKey` rotation) | **Completed** | **25 passed / 0 failed** | `8ba75ad` |
| **5** | `activations` (V1/V2/VanFlow APIs, row locking, nonce guard, Offline Engine) | **Completed** | **29 passed / 0 failed** | `393c6b9` |
| **6** | `devices` (registry, signal sync, transfers, TradeFlow JSON import, recovery) | **Completed** | **31 passed / 0 failed** | `c4f6878` |
| **7** | `billing` (payments, renewals, real MRR/ARR) & `notifications` (Celery Beat EN/AR) | **Completed** | **34 passed / 0 failed** | `e4ea505` |
| **8** | `diagnostics` (`LIC-001`–`LIC-016`) & `portal` (isolated `/portal/` self-service) | **Completed** | **36 passed / 0 failed** | `42dabbe` |
| **9** | `dashboard` (Bootstrap 5 Admin Portal, Chart.js, Light/Dark, EN LTR / AR RTL, Sparkwings branding, UI forms) | **Completed** | **37 passed** *(+4 UI checks → 41 total)* | `4a397a2`, `3eecd51` |
| **10** | Hardening, `import_legacy_v1`, `generate_signing_key`, secret scan, Nginx config, CI/CD, cutover runbook | **Completed** | **40 passed / 0 failed** *(41/41 post-UI)* | `03ebfa7` — `deploy/`, `.github/workflows/ci.yml`, `apps/licensing/management/commands/` |
