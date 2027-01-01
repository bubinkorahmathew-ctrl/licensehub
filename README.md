# Sparkwings License Hub 2.0

**One Platform. Complete License Control.**  
Built for **Sparkwings Innovations** using Python 3.12, Django 5.2 LTS, Django REST Framework, PostgreSQL 17, Redis 7, Celery + Beat, Ed25519 signing, and Bootstrap 5 (Light/Dark, English LTR + Arabic RTL).

---

## Safety & Isolation Invariants
1. **Isolated deployment:** Runs strictly inside `/opt/licensehub-v2` on internal port **`8801`** with isolated Docker network (`licensehub_v2_net`) and volumes (`licensehub_v2_pgdata`, `licensehub_v2_redis`). Never touches `/opt/licensehub` (port `8800`), Odoo, PostgreSQL, n8n, or existing Caddy/Nginx containers.
2. **Zero plaintext keys at rest:** Activation keys (`>=200` bits CSPRNG entropy) are displayed **once** on issuance/rotation and stored only as salted HMAC-SHA256 digests. Ed25519 private keys live strictly outside the repo, image, and database.
3. **Immutable audit trail & snapshots:** `AuditLog` is append-only, secret-scrubbed, and SHA-256 hash-chained. Issued `License.entitlements_snapshot` records are immutable and always retain mandatory compliance features (`zatca`, `zatca_phase1`, `zatca_phase2`, `accounting`, `printing`, `receipts`).
4. **Data Protection Policy:** Expiry or suspension never deletes or hides customer data; historical records, printing, exports, backups, credit notes, and **ZATCA Phase 2** submission remain accessible.

---

## Architecture (`apps/`)
| App | Responsibility |
|---|---|
| `core` | Health probes (`/health/`, `/health/ready/`), correlation ID middleware, secret scrubber, soft-archive base models |
| `accounts` | Email-first Custom `User`, **7 RBAC roles**, encrypted TOTP MFA + recovery codes, tenant isolation, immutable `AuditLog` |
| `products` | Pre-seeded catalog (`tradeflow`, `vanflow`, `gymflow`, `knockout`), 7 editions with V1 aliases, 6 deployment types, compliance flags |
| `customers` | `Reseller`, `Customer` (auto `SWC-`/`SWR-` codes, EN/AR, VAT/CR/WhatsApp, CSV import/export with formula guard, soft-archive only) |
| `licensing` | Multi-currency `Plan` (`SAR`/`INR`/`USD`/`AED`), CSPRNG keys, legacy `SW-` support, immutable snapshots, Ed25519 `SigningKey` rotation (`kid`) |
| `activations` | TradeFlow V1 (`/v1/activate/`, `/v1/verify/`), VanFlow adapter (`/v1/activations`, `/v1/validations`, `/v1/releases`), V2 API, `SELECT ... FOR UPDATE` row locking, nonce replay guard, Offline Activation Engine (`*.lic` / `.vflic`) |
| `devices` | Device registry (auto-synced via signal), atomic release/deactivate, transfers, TradeFlow transfer JSON import, reinstall recovery |
| `billing` | Manual/bank/cash/online-ready `Payment` (`SWP-`), `Renewal` workflows, real DB-backed MRR/ARR & pending renewals |
| `notifications` | 18 pre-seeded EN/AR templates (`30, 15, 7, 3, 1, 0` days × Email/In-App/WhatsApp), deduplicated Celery Beat task |
| `diagnostics` | Structured error codes `LIC-001`–`LIC-016` (safe customer messages vs redacted correlation-ID internals) |
| `portal` | Isolated Customer Self-Service Portal at `/portal/` and `/api/v2/portal/` |
| `dashboard` | Custom Bootstrap 5 Admin Portal at `/dashboard/` (Chart.js real metrics, Light/Dark, EN LTR / AR RTL, UI forms for customers, show-once license issuance, key rotation, and offline `*.lic` downloads) |

---

## Quick Start (Local Development)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt
.\.venv\Scripts\python.exe manage.py migrate --settings=config.settings.dev
.\.venv\Scripts\python.exe manage.py createsuperuser --settings=config.settings.dev
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8801 --settings=config.settings.dev
```
- **Admin Dashboard:** `http://127.0.0.1:8801/dashboard/`
- **Customer Portal:** `http://127.0.0.1:8801/portal/`
- **OpenAPI / Swagger:** `http://127.0.0.1:8801/api/v2/docs/`
- **Django Admin (Superuser only):** `http://127.0.0.1:8801/admin/`

## Production Staging & Cutover (Ubuntu 24.04 LTS)
See:
- [deploy/DEPLOYMENT_RUNBOOK.md](deploy/DEPLOYMENT_RUNBOOK.md) — staging setup, key mounting, legacy `import_legacy_v1`, Nginx cutover, and rollback
- [COMPATIBILITY_REPORT.md](COMPATIBILITY_REPORT.md) — TradeFlow V1 & VanFlow ERP contract verification
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — 10-phase roadmap & test tracker

### Verification Commands
```bash
ruff check config apps tests
python manage.py check --settings=config.settings.test
python manage.py makemigrations --check --dry-run --settings=config.settings.test
pytest -v
```
