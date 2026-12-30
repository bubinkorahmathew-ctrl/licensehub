"""Custom User, RBAC roles, TOTP MFA devices, and immutable AuditLog."""

from __future__ import annotations

import hashlib
import json
import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.core.exceptions import PermissionDenied
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from apps.core.models import SoftArchiveModel, SoftArchiveQuerySet, TimeStampedModel
from apps.core.scrubber import scrub_data, scrub_text


class Role(models.TextChoices):
    SUPER_ADMIN = "super_admin", _("Super Admin")
    LICENSE_ADMIN = "license_admin", _("License Admin")
    SALES_EXECUTIVE = "sales_executive", _("Sales Executive")
    ACCOUNTS_EXECUTIVE = "accounts_executive", _("Accounts Executive")
    TECHNICAL_SUPPORT = "technical_support", _("Technical Support")
    RESELLER = "reseller", _("Reseller")
    CUSTOMER = "customer", _("Customer")


ADMIN_MFA_ROLES = frozenset(
    {
        Role.SUPER_ADMIN,
        Role.LICENSE_ADMIN,
        Role.ACCOUNTS_EXECUTIVE,
        Role.TECHNICAL_SUPPORT,
    }
)

INTERNAL_STAFF_ROLES = frozenset(
    {
        Role.SUPER_ADMIN,
        Role.LICENSE_ADMIN,
        Role.SALES_EXECUTIVE,
        Role.ACCOUNTS_EXECUTIVE,
        Role.TECHNICAL_SUPPORT,
    }
)


class Language(models.TextChoices):
    EN = "en", _("English")
    AR = "ar", _("Arabic")


class Theme(models.TextChoices):
    LIGHT = "light", _("Light")
    DARK = "dark", _("Dark")


class UserManager(BaseUserManager.from_queryset(SoftArchiveQuerySet)):
    """Email-first user manager supporting soft-archive filtering."""

    use_in_migrations = True

    def _create_user(self, email: str, password: str | None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        normalized = self.normalize_email(email).strip().lower()
        user = self.model(email=normalized, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.full_clean(exclude=["password"])
        user.save(using=self._db)
        return user

    def create_user(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        extra_fields.setdefault("role", Role.CUSTOMER)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email: str, password: str | None = None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("role", Role.SUPER_ADMIN)
        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        return self._create_user(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin, SoftArchiveModel):
    """Custom user supporting 7 RBAC roles and strict tenant isolation."""

    email = models.EmailField(_("email address"), unique=True, db_index=True)
    full_name = models.CharField(_("full name (EN)"), max_length=150)
    full_name_ar = models.CharField(_("full name (AR)"), max_length=150, blank=True)
    phone = models.CharField(_("phone"), max_length=32, blank=True)

    role = models.CharField(
        _("role"),
        max_length=32,
        choices=Role.choices,
        default=Role.CUSTOMER,
        db_index=True,
    )

    # Tenant isolation identifiers (linked to Customer/Reseller records in Phase 3)
    reseller_scope_id = models.UUIDField(null=True, blank=True, db_index=True)
    customer_scope_id = models.UUIDField(null=True, blank=True, db_index=True)

    preferred_language = models.CharField(
        max_length=5, choices=Language.choices, default=Language.EN
    )
    preferred_theme = models.CharField(max_length=10, choices=Theme.choices, default=Theme.LIGHT)

    mfa_enabled = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")
        ordering = ["email"]
        indexes = [
            models.Index(fields=["role", "is_active", "is_archived"]),
            models.Index(fields=["reseller_scope_id", "customer_scope_id"]),
        ]

    def __str__(self) -> str:
        return f"{self.email} ({self.get_role_display()})"

    @property
    def requires_mfa(self) -> bool:
        return bool(self.is_superuser or self.role in ADMIN_MFA_ROLES)

    @property
    def is_internal_staff(self) -> bool:
        return bool(self.is_superuser or self.role in INTERNAL_STAFF_ROLES)

    def archive(self):
        self.is_active = False
        if not self.is_archived:
            self.is_archived = True
            self.archived_at = timezone.now()
        self.save(update_fields=["is_active", "is_archived", "archived_at", "updated_at"])


class MFADevice(TimeStampedModel):
    """TOTP authenticator device storing only an HKDF+Fernet-encrypted secret."""

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="mfa_device")
    label = models.CharField(max_length=64, default="Authenticator App")
    secret_encrypted = models.TextField()
    is_confirmed = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    last_verified_step = models.BigIntegerField(null=True, blank=True)
    recovery_code_hashes = models.JSONField(default=list, blank=True)

    class Meta:
        verbose_name = _("MFA device")
        verbose_name_plural = _("MFA devices")

    def __str__(self) -> str:
        state = "confirmed" if self.is_confirmed else "pending"
        return f"MFA({self.user.email}, {state})"


class ImmutableAuditLogError(PermissionDenied):
    """Raised on any attempt to mutate or delete immutable AuditLog rows."""


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableAuditLogError("Audit logs are immutable and cannot be updated.")

    def delete(self):
        raise ImmutableAuditLogError("Audit logs are immutable and cannot be deleted.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ImmutableAuditLogError("Audit logs are immutable and cannot be bulk-updated.")


class AuditLogManager(models.Manager.from_queryset(AuditLogQuerySet)):
    pass


class AuditLog(models.Model):
    """Append-only, sensitive-field-scrubbed, hash-chained audit trail."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(default=timezone.now, editable=False, db_index=True)
    correlation_id = models.CharField(max_length=64, blank=True, db_index=True)

    actor = models.ForeignKey(
        User,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_logs",
    )
    actor_email = models.EmailField(blank=True, db_index=True)
    actor_role = models.CharField(max_length=32, blank=True)

    action = models.CharField(max_length=100, db_index=True)
    resource_type = models.CharField(max_length=100, blank=True, db_index=True)
    resource_id = models.CharField(max_length=100, blank=True, db_index=True)

    ip_address = models.CharField(max_length=64, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)

    changes = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    prev_hash = models.CharField(max_length=64, blank=True, editable=False)
    record_hash = models.CharField(max_length=64, unique=True, editable=False)

    objects = AuditLogManager()

    class Meta:
        verbose_name = _("audit log")
        verbose_name_plural = _("audit logs")
        ordering = ["-created_at", "-id"]
        default_permissions = ("view",)
        indexes = [
            models.Index(fields=["action", "created_at"]),
            models.Index(fields=["resource_type", "resource_id"]),
        ]

    def __str__(self) -> str:
        return f"[{self.created_at.isoformat()}] {self.action} by {self.actor_email or 'system'}"

    def _compute_hash(self) -> str:
        canonical = json.dumps(
            {
                "id": str(self.id),
                "created_at": self.created_at.isoformat(),
                "correlation_id": self.correlation_id,
                "actor_email": self.actor_email,
                "actor_role": self.actor_role,
                "action": self.action,
                "resource_type": self.resource_type,
                "resource_id": self.resource_id,
                "ip_address": self.ip_address,
                "changes": self.changes,
                "metadata": self.metadata,
                "prev_hash": self.prev_hash,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableAuditLogError("Audit logs are immutable and cannot be modified.")

        # Always scrub sensitive values before persisting
        self.action = scrub_text(self.action)[:100]
        self.user_agent = scrub_text(self.user_agent)[:512]
        self.changes = scrub_data(self.changes or {})
        self.metadata = scrub_data(self.metadata or {})

        if not self.prev_hash:
            last = (
                AuditLog.objects.order_by("-created_at", "-id")
                .values_list("record_hash", flat=True)
                .first()
            )
            self.prev_hash = last or ("0" * 64)

        self.record_hash = self._compute_hash()
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableAuditLogError("Audit logs are immutable and cannot be deleted.")
