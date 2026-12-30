# Sparkwings License Hub 2.0 — Compatibility & Migration Report (Phase 1)

**Date:** 2026-12-30  
**Phase:** Phase 1 — Discovery & Compatibility Audit (Read-Only)  
**Target Deployment Path:** `/opt/licensehub-v2` (Ubuntu 24.04 LTS, internal port `8801`)  
**Current Workspace Path:** `d:\My files\New project\LicenseHub`  
**Production Target (Untouched):** `/opt/licensehub` (internal port `8800`, `https://license.sparkwings.co.in`)

---

## 1. Inspection Scope & Environment Verification

> [!IMPORTANT]
> **Environment Transparency Notice:** This audit ran inside a local Windows workspace (`d:\My files\New project\LicenseHub`), which started empty. The remote Ubuntu production path `/opt/licensehub`, its Docker daemon, PostgreSQL/SQLite database, and live containers are **not reachable** from this workstation (`Test-Path "/opt/licensehub"` = `False`; WSL = `E_ACCESSDENIED`; `docker` CLI not installed). No production files, databases, or containers were touched, and **no private keys or credential files were read or printed**.

### Sources Inspected (Read-Only)
| Source | Status | Files Read |
|---|---|---|
| Production Hub (`/opt/licensehub`) | **Not reachable from this workstation** | None (see §6 for safe read-only operator commands to export schema/model metadata) |
| TradeFlow ERP (`d:\My files\New project\TradeFlowERP`) | **Inspected (read-only)** | `docs/licensing.md`, `apps/licensing/trusted_keys.json`, `apps/licensing/{apps,checks,claims,device,guard,hub,models,schedule,services,status,store,views}.py`, `devtools/mock_license_hub.py`, `tests/unit/test_license_{claims,hub}.py`, `tests/integration/test_licensing.py` |
| TradeFlow credential file (`license credential and pub ky.txt`) | **Intentionally skipped** | Skipped to comply with Safety Rule #4 (never read/log/expose credentials or keys) |
| VanFlow ERP (`d:\My files\New project\VanFlow-ERP`) | **Inspected (read-only)** | `docs/VANFLOW_LICENSE_HUB_CONTRACT.md`, `docs/VANFLOW_LICENSE_PLAN.md`, `src/licensing/api.ts` |
| Gym Management (`d:\My files\New project\Gym_management`) | **Inspected directory layout** | PyQt6 desktop app (`gym.db`); no licensing module implemented yet |
| Boxing Academy / Knockout (`d:\My files\New project\boxing_acadamy`) | **Inspected directory layout** | PHP/SQL web app; no licensing module implemented yet |

---

## 2. Production `/opt/licensehub` Schema vs. Proposed V2 Schema Mapping

Because `/opt/licensehub` is not accessible from this workstation, the **Legacy V1 Column** below represents the **minimum logical contract inferred from TradeFlow's integration spec** (marked `[TO VERIFY]` until the server inspection output from §6 is provided).

| Domain | Legacy V1 (`/opt/licensehub`) `[TO VERIFY]` | Proposed V2 (`apps/*` under `/opt/licensehub-v2`) | Migration Notes |
|---|---|---|---|
| **Auth / Users** | Django `auth.User` (assumed admin-only) | `accounts.User` (Custom User, 7 RBAC roles: `Super Admin`, `License Admin`, `Sales Executive`, `Accounts Executive`, `Technical Support`, `Reseller`, `Customer`), `accounts.MFADevice` (TOTP), `accounts.AuditLog` (immutable, field-scrubbed) | Map existing superusers to `Super Admin`; staff users to `License Admin`. Never migrate password hashes into logs. |
| **Products** | String slug (`"tradeflow"`, etc.) | `products.Product` (`slug`, `name_en`, `name_ar`, `key_prefix`, `deployment_types`, `is_active`), `products.Edition` (`slug`, `name`, `v1_edition_alias`), `products.Feature` (`code`, `name`, `is_mandatory_compliance`), pre-seeded: `tradeflow` (`SW-TF-`), `vanflow` (`SW-VF-`), `gymflow` (`SW-GP-`), `knockout` (`SW-KO-`) | Add `v1_edition_alias` so V2 editions (`Basic`, `Standard`, `Professional`, `Enterprise`, `Custom`) safely map to TradeFlow's accepted V1 values (`""`, `"lite"`, `"pro"`). |
| **Customers** | Customer table/record (exact fields `[TO VERIFY]`) | `customers.Customer` (auto-generated `customer_code`, `company_name_en`, `company_name_ar`, `contact_name`, `email`, `phone`, `whatsapp`, `vat_number`, `cr_number`, `reseller` FK, `is_archived`, `archived_at` — soft-archive only) | Preserve original legacy ID in `legacy_id` column for idempotent re-runs of migration scripts and audit traceability. |
| **Plans & Licensing** | License record with UUID, key (`SW-...`), status, issued/expiry, limits, features (`[TO VERIFY]`) | `licensing.Plan` (`SAR`/`INR`/`USD`/`AED`, duration, `v1_type_alias`, default limits/features), `licensing.License` (`id` UUID preserved, `key_prefix`, `key_hint`, `key_digest` HMAC-SHA256 + salt, `is_legacy_key`, `entitlements_snapshot` immutable JSON, `status`, `expires_at` nullable for perpetual, `max_installations`, `offline_lease_days` default `7`), `licensing.SigningKey` (`kid`, public key PEM/raw hex, env var/secret-store key ref, `is_active`, `retired_at`) | **Critical:** Preserve exact legacy `license` UUID so already-activated clients continue matching `before.license_id == licence.license_id` for anti-rollback checks! Store existing `SW-` keys as salted HMAC-SHA256 digests (`key_digest`) and discard plaintext after migration verification. |
| **Activations & Nonces** | Activation / device binding table (`[TO VERIFY]`) | `activations.Activation` (row-locked via `SELECT ... FOR UPDATE`), `activations.ConsumedNonce` (`nonce` unique per license/product, `source` online/offline, `consumed_at`), `activations.OfflineRequest` (supports V2 and legacy V1 JSON uploads, configurable validity window, generated `*.lic` audit metadata without storing keys) | Legacy activation rows map `device` -> `device_fingerprint` with `installation_id=""` until the client upgrades to V2. |
| **Devices** | Device fingerprint (`64 hex`) (`[TO VERIFY]`) | `devices.Device` (`device_fingerprint`, `installation_id`, `os_info`, `app_version`, `last_ip`, `status`: active/released/transferred/revoked), `devices.DeviceTransfer` (old/new fingerprint, reason, approver, timestamps) | Support TradeFlow's `make_transfer_file()` JSON (`{"request":"device-transfer","product":"tradeflow","license":...,"old_device":...,"new_device":...,"ts":...}`). |
| **Billing** | None or basic notes (`[TO VERIFY]`) | `billing.Invoice` / `billing.Payment` (manual/bank/cash/online-ready), `billing.Renewal`, MRR/ARR aggregation queries backed by PostgreSQL | All financial metrics computed strictly from real DB records (zero mock data). |
| **Notifications** | None (`[TO VERIFY]`) | `notifications.Template` (editable EN/AR Email, In-App, WhatsApp Business API), `notifications.ReminderLog` (`30, 15, 7, 3, 1, 0` days via Celery Beat) | Deduplicate per `(license_id, threshold_days, cycle_expiry_date)`. |
| **Diagnostics** | Basic logs (`[TO VERIFY]`) | `diagnostics.DiagnosticEvent` (`code` `LIC-001`–`LIC-016`, `correlation_id` UUID, safe customer message, internal redacted context) | Scrub `Authorization` headers, bearer keys, and signing keys before persistence. |
| **Portals** | Django Admin (`[TO VERIFY]`) | Custom Bootstrap 5 Admin Portal (`dashboard`, Light/Dark, EN LTR / AR RTL) + isolated Customer Self-Service Portal (`/portal/`) | Restrict Django Admin to technical superusers only. |

---

## 3. Zero-Downtime Migration Strategy (Without Invalidating Live Clients)

### 3.1 Existing Customer Records & History
- Run a **read-only export** (JSONL) from `/opt/licensehub` (never directly altering its DB).
- Import into `/opt/licensehub-v2` PostgreSQL 17 using an idempotent management command (`import_legacy_v1 --dry-run` first, then transactional import) keyed on `legacy_id` and `license.id` (UUID).
- Preserve original `created_at`, `issued_at`, `expires_at`, and historical activation timestamps.

### 3.2 Existing `SW-` Activation Keys
- Legacy `SW-` keys **must remain valid** so installed clients continue calling `POST /v1/verify/` seamlessly with their Fernet-encrypted Bearer key.
- During migration:
  1. Compute `digest = HMAC-SHA256(LICENSE_KEY_HMAC_SECRET, normalized_key)` (with per-record salt stored alongside or versioned pepper ID so key rotation is possible).
  2. Populate `key_prefix` (e.g., `SW-`), `key_hint` (last 4 characters for operator identification), `key_digest`, `digest_version`, and `is_legacy_key=True`.
  3. **Zero plaintext storage:** The import script reads keys from the read-only export stream in memory, hashes them immediately, and never writes plaintext keys into V2 DB, logs, or audit entries.
  4. Lookup order on `/v1/activate/` and `/v1/verify/`: normalize Bearer key → compute digest → indexed exact lookup using constant-time digest comparison (`hmac.compare_digest`).
  5. New keys generated in V2 use `secrets` (>=192 bits entropy) with product prefixes (`SW-TF-`, `SW-VF-`, `SW-GP-`, `SW-KO-`), displayed **once** upon generation.

### 3.3 Ed25519 Signing Key Continuity & Rotation (`kid`)
- **Critical Finding:** `TradeFlowERP/apps/licensing/trusted_keys.json` currently contains `{"keys": []}`. Before the first production TradeFlow release, the live hub's raw 32-byte Ed25519 public key (hex or Base64) must be placed in `trusted_keys.json`.
- **When migrating from `/opt/licensehub` to `/opt/licensehub-v2`:**
  1. Mount the **existing** production Ed25519 private key file (read-only Docker secret volume, mode `0400`, outside the repo/image) into `/opt/licensehub-v2` with a stable `kid` (e.g., `sw-ed25519-2026-01`). **Never copy or commit it into the repo or print it in logs.**
  2. All already-issued offline `*.lic` files and cached online licenses remain valid against TradeFlow's `trusted_keys.json`.
  3. For future key rotation: generate a new key pair with a new `kid` (e.g., `sw-ed25519-2027-01`), publish both public keys to clients first (`trusted_keys.json` supports a list of keys; VanFlow supports `{key_id: base64}` dict), switch active signing `kid` on the hub, and retire the old key only after `max(offline_lease_days)` + customer upgrade window.
  4. **VanFlow reserved prefix:** Never generate a `kid` starting with `dev-mock-`.

---

## 4. Verified TradeFlow ERP V1 Contract & Edge Cases Discovered

Every item below was verified directly against `TradeFlowERP/apps/licensing/` source code and tests:

### 4.1 Request & Transport Rules (`hub.py`, `device.py`, `services.py`)
| Aspect | TradeFlow Client Behavior | V2 Hub Requirement |
|---|---|---|
| Base URL | `LICENSE_HUB_URL=https://license.sparkwings.co.in/v1/` (HTTPS strictly required) | Terminate TLS at reverse proxy. |
| Redirects | `_NoRedirect` blocks ALL `301/302/303/307/308` redirects (treated as `HubUnavailable`) | Serve `POST /v1/activate/` and `POST /v1/verify/` **directly with trailing slash** — never redirect! |
| Auth Header | `Authorization: Bearer <activation_key>` (regex `[A-Za-z0-9._~+/=-]{8,200}`) | Accept Bearer token; never log header value; validate format early. |
| Request Body | `{"product": "tradeflow", "device": "<64 hex>", "nonce": "<64 hex>", "ts": <unix_int>}` | Same schema for both `activate/` and `verify/`. Note: `installation_id` is **not** sent by V1. |
| `device` Derivation | `SHA-256("tradeflow|<installation_id>|<machine_guid_or_cloud>")` | Treat as opaque 64-char lowercase hex `device_fingerprint`. Match idempotently on `(license, device_fingerprint)` when `installation_id` is absent. |
| Max Response Size | `100,000` bytes HTTP body; `32,768` bytes decoded JSON payload (`65,536` hex chars) | Enforce compact JSON serialization (`separators=(",", ":")`) well under limits. |
| HTTP Error Semantics | `404, 408, 429, 301-308, 5xx` → `HubUnavailable` (keeps old license working). Other `4xx` (`400, 401, 403, 409, 422`) or `200` without `payload` containing `{"status": "<known>"}` → `HubRefused` | **Never return `404` for invalid/unknown keys.** Return `401`/`403` with `{"status": "unregistered"}` (or signed refusal payload for known licenses so `verify()` can persist revocation/suspension). |

### 4.2 Signature Envelope & Payload Strictness (`claims.py`)
| Field / Rule | TradeFlow Validation (`read_license`) | Edge Case / Risk |
|---|---|---|
| Signature Target | Accepts Ed25519 signature over **decoded JSON bytes (`raw`)** OR hex text bytes (`payload.encode()`); hex or Base64 signature | **Standardize on:** `payload = raw.hex()` (lowercase hex of UTF-8 JSON bytes) and `signature = key.sign(raw).hex()` (lowercase hex). |
| Top-level `kid` | `read_license()` only reads `payload` and `signature`; `store.save_license()` discards extra keys | Safe to include `"kid"` in offline `*.lic` and V2 responses (and optional in V1 JSON envelope) without breaking TradeFlow. |
| `product` | Must equal `"tradeflow"` (exact lowercase match) | Do **not** return `"TRADEFLOW"` or `"TradeFlow ERP"`. |
| `status` | Must be in `{"active", "expired", "suspended", "capacity", "released", "unregistered", "clock", "refresh_required"}` | Any other value raises `InvalidLicense`. Refusals only require `product`, `device`, `status`, `nonce`, `issued` (and optional `license`). |
| `license` | Required non-empty string (`<=200` chars) when `status == "active"` | Use stable License UUID (`str(license.id)`). |
| `nonce` | Constant-time exact match against request `nonce` | Must echo back verbatim for **both** online and offline responses. |
| `issued`, `until`, `expires` | Strict Python `int` (`type(v) is int`, `> 0`; rejects floats & bools). `expires` key **must exist**; `null` allowed **only** for `type == "perpetual"` (or `""`) | Never omit `expires` for perpetual licenses — always send `"expires": null`. |
| Clock Check (Online) | `abs(now - issued) <= 300s` (5 min) on online `activate()` and `verify()` | Ensure Hub container runs NTP-synced UTC (`tzdata` + UTC). |
| Anti-Rollback | Rejects if same `license_id` + `device` and `new.issued < old.issued` | Always generate monotonically fresh `issued = int(time.time())`. |
| Offline Lease (`until`) | TradeFlow enforces `until` strictly with zero grace after `expires`. Original 27 Dec sample had `24h`, owner chose **7 days** | Set `until = min(issued + lease_days * 86400, expires)` (default `7` days; never past `expires` for fixed-term plans). |
| `edition` | Optional; if non-empty, **must** be `"lite"` or `"pro"` (lowercased) | **CRITICAL:** Sending `"basic"`, `"standard"`, `"professional"`, `"enterprise"`, `"trial"`, or `"custom"` **breaks TradeFlow V1** (`InvalidLicense("unknown edition")`). Map via `Edition.v1_edition_alias`. |
| `type` | Optional; if non-empty, **must** be `"trial"`, `"monthly"`, `"annual"`, or `"perpetual"` | **CRITICAL:** Sending `"quarterly"`, `"multi-year"`, `"2-year"`, or `"custom"` **breaks TradeFlow V1**. Map via `Plan.v1_type_alias`. |
| `limits` | Dict **MUST contain** `"users"`, `"pos"`, `"branches"`. `"warehouses"` optional (`None` = unlimited). Values must be `int >= 0` or `null` (no bools/floats/strings). Extra keys (e.g., `"companies"`) are silently ignored | Always emit `users`, `pos`, `branches`, `warehouses`, and optionally `companies`. |
| `features` | Must be `list[str]`. Note: Pro needs `"bill_reading"` (`Operation.READ_BILL`) which was missing from the 27 Dec sample! `"zatca"` is ignored by TradeFlow (always allowed) | Seed `"bill_reading"` on `tradeflow` Pro plans. Keep ZATCA/print/export/backup/credit-note always allowed regardless of license status. |
| Offline Transfer File | `{"request": "device-transfer", "product": "tradeflow", "license": "<uuid>", "old_device": "...", "new_device": "...", "ts": <int>}` | Support uploading this JSON in Admin/Support transfer workflow. |
| Offline Request File | `{"product": "tradeflow", "device": "<64 hex>", "nonce": "<64 hex>", "ts": <int>}` (no activation key inside!) | Accept in Offline Activation Engine **without** enforcing 5-min online `ts` check; apply configurable transfer validity window (e.g., 24h–7d) and record consumed `nonce`. |

---

## 5. Additional Client Integration Discovered: VanFlow ERP Contract Differences

Inspecting `VanFlow-ERP/docs/VANFLOW_LICENSE_HUB_CONTRACT.md` revealed that **VanFlow expects a distinct API contract** from TradeFlow V1. Planning for this adapter inside `apps/activations` now avoids breaking changes later:

| Dimension | TradeFlow ERP (Legacy V1) | VanFlow ERP (`vanflow-license/1`) |
|---|---|---|
| Product Code | `"tradeflow"` (lowercase) | `"VANFLOW"` (uppercase — alias to `vanflow`) |
| Online Endpoints | `POST /v1/activate/`, `POST /v1/verify/` | `POST /v1/activations`, `POST /v1/validations`, `POST /v1/releases` |
| Envelope | `{"payload": "<hex>", "signature": "<hex>"}` | `{"license": {"format": "vanflow-license/1", "key_id": "...", "payload": "<b64url>", "signature": "<b64url>"}}` |
| Timestamps | Unix `int` seconds (`issued`, `expires`, `until`) | ISO 8601 UTC strings (`issued_at`, `valid_from`, `expires_at`) |
| Limits Keys | `users`, `pos`, `branches`, `warehouses`, `companies` | `max_vans`, `max_salesmen`, `max_users`, `max_branches`, `max_companies` |
| Offline File | `tradeflow-request.json` → `*.lic` (`nonce` 64 hex) | `vanflow-license-request/1` (`kind`: `activation`/`release`, `nonce` 32 hex) → `.vflic` |
| Error Format | `{"status": "<known_status>"}` | `{"error": {"code": "...", "message": "..."}}` |
| Device Identity | `device` (64 hex SHA-256) | `installation_id` (`inst-<32 hex>` or `cloud-<slug>-<16 hex>`) |

> [!TIP]
> Recommend implementing TradeFlow V1 strictly under `/v1/activate/` & `/v1/verify/`, VanFlow adapter routes under `/v1/activations`, `/v1/validations`, `/v1/releases` (feature-flagged or phased in Phase 5/6), and unified Sparkwings V2 API under `/v2/`.

---

## 6. Production `/opt/licensehub` & Container Status Verification

| Check | Result | Evidence |
|---|---|---|
| `/opt/licensehub` files modified | **NO (Untouched)** | Not reachable / not accessed from this Windows environment |
| Production containers (port `8800`, Odoo, PostgreSQL, n8n, Caddy/Nginx) touched | **NO (Untouched)** | No Docker commands executed against any host |
| Private Ed25519 keys exposed/logged | **NO** | `license credential and pub ky.txt` intentionally skipped; no `.env` or `.pem` read |

### Read-Only Commands for Server Operator (To Finalize §2)
Run these **read-only** commands on the Ubuntu 24.04 LTS server to attach `/opt/licensehub` metadata for final migration script mapping (none of these print private keys or plaintext `.env` secrets):

```bash
# 1. Verify running containers & ports (read-only)
docker ps --format "table {{.Names}}\t{{.Image}}\t{{.Ports}}\t{{.Status}}"

# 2. List /opt/licensehub layout (excluding venv, .env, keys)
find /opt/licensehub -maxdepth 3 -not -path '*/.*' -not -path '*/venv/*' -not -path '*/__pycache__/*'

# 3. Inspect Django models, URLs, views, and migration filenames (read-only)
ls -la /opt/licensehub/*/migrations/
grep -rn "class " /opt/licensehub/*/models.py /opt/licensehub/*/views.py
cat /opt/licensehub/*/urls.py

# 4. Confirm key file location & permissions ONLY (never cat private key!)
ls -la /opt/licensehub/keys/ 2>/dev/null || find /opt/licensehub -name "*.pem" -ls
```
