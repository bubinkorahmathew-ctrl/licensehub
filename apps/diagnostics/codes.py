"""Structured error code catalog LIC-001 through LIC-016 (safe customer vs internal text)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DiagnosticCodeSpec:
    code: str
    title: str
    customer_message_en: str
    customer_message_ar: str
    internal_hint: str
    http_status: int
    severity: str


LIC_ERROR_SPECS: tuple[DiagnosticCodeSpec, ...] = (
    DiagnosticCodeSpec(
        "LIC-001", "Invalid Key Format",
        "The activation key format is invalid. Enter the key exactly as provided.",
        "صيغة مفتاح التفعيل غير صالحة. يرجى إدخال المفتاح كما تم تزويدك به.",
        "Bearer key failed format validation before HMAC lookup.", 400, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-002", "License Not Found",
        "This activation key is not registered. Contact Sparkwings support.",
        "مفتاح التفعيل غير مسجل. تواصل مع دعم سباركوينجز.",
        "No matching key_lookup_hash or constant-time digest mismatch.", 401, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-003", "Product Mismatch",
        "This activation key belongs to a different Sparkwings product.",
        "مفتاح التفعيل يخص منتجاً آخر من سباركوينجز.",
        "Resolved product.id != license.product_id.", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-004", "License Expired",
        "Your license has expired. Existing data, exports, and ZATCA Phase 2 stay accessible.",
        "انتهت صلاحية الترخيص. ستبقى السجلات والتصدير والزكاة متاحة.",
        "effective_status evaluated to expired (now >= expires_at).", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-005", "License Suspended",
        "Your license is suspended. Contact Sparkwings support to restore new transactions.",
        "الترخيص موقوف مؤقتاً. تواصل مع دعم سباركوينجز.",
        "License status is suspended.", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-006", "License Revoked",
        "This license has been revoked and cannot be activated.",
        "تم إلغاء هذا الترخيص ولا يمكن تفعيله.",
        "License status is revoked (maps to suspended in V1 clients).", 403, "error",
    ),
    DiagnosticCodeSpec(
        "LIC-007", "Device Limit Reached",
        "All installation seats for this license are currently in use.",
        "تم استخدام جميع أجهزة هذا الترخيص.",
        "Active Activation count >= license.max_installations under row lock.", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-008", "Device Released",
        "This device was released from the license. Activate again or request support.",
        "تم تحرير هذا الجهاز من الترخيص. يرجى إعادة التفعيل.",
        "Verify requested on a released or deactivated binding.", 403, "info",
    ),
    DiagnosticCodeSpec(
        "LIC-009", "Device Mismatch",
        "This license certificate belongs to a different computer or installation.",
        "شهادة الترخيص تخص جهازاً مختلفاً.",
        "Signed device_fingerprint != requesting device.", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-010", "Clock Skew Detected",
        "Your system date/time is out of sync. Correct the clock and retry.",
        "تاريخ أو وقت النظام غير مضبوط. يرجى تصحيح الساعة والمحاولة مجدداً.",
        "abs(server_ts - request_ts) > ONLINE_CLOCK_TOLERANCE_SECONDS.", 403, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-011", "Nonce Replay Detected",
        "This request has already been processed. Generate a fresh request and retry.",
        "تم استخدام هذا الطلب مسبقاً. يرجى إنشاء طلب جديد.",
        "UniqueConstraint hit on ConsumedNonce(product_slug, nonce).", 409, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-012", "Offline Request Expired",
        "The offline request file has exceeded the allowed transfer validity window.",
        "انتهت صلاحية ملف الطلب غير المتصل. يرجى إنشاء ملف جديد.",
        "request_ts outside OFFLINE_REQUEST_MAX_AGE_HOURS window.", 400, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-013", "Malformed Request Payload",
        "The activation request is incomplete or damaged. Please try again.",
        "طلب التفعيل غير مكتمل أو تالف.",
        "JSON schema/field validation failure (device/nonce/ts).", 400, "warning",
    ),
    DiagnosticCodeSpec(
        "LIC-014", "Signing Key Unavailable",
        "The licensing server is temporarily unable to sign certificates. Retry shortly.",
        "تعذر توقيع الشهادة مؤقتاً. يرجى المحاولة لاحقاً.",
        "No active SigningKey or private_key_ref unreadable on host.", 503, "critical",
    ),
    DiagnosticCodeSpec(
        "LIC-015", "Database Lock Timeout",
        "The licensing service is busy. Please retry in a few moments.",
        "الخدمة مشغولة مؤقتاً. يرجى إعادة المحاولة.",
        "PostgreSQL SELECT ... FOR UPDATE contention or DB error.", 503, "critical",
    ),
    DiagnosticCodeSpec(
        "LIC-016", "Rate Limit Exceeded",
        "Too many requests. Please wait a minute and try again.",
        "تم تجاوز عدد الطلبات المسموح به. يرجى الانتظار والمحاولة مجدداً.",
        "DRF/Redis throttle triggered for client IP or key.", 429, "warning",
    ),
)

LIC_ERROR_MAP: dict[str, DiagnosticCodeSpec] = {spec.code: spec for spec in LIC_ERROR_SPECS}
LIC_CODE_CHOICES = [(spec.code, f"{spec.code} — {spec.title}") for spec in LIC_ERROR_SPECS]
