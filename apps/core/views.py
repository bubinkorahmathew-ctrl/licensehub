"""Liveness and readiness endpoints for container orchestration."""

from django.core.cache import cache
from django.db import connection
from django.http import JsonResponse


def liveness(request):
    """Lightweight liveness check used by Docker/Nginx health probes."""
    return JsonResponse({"status": "ok", "service": "licensehub-v2"})


def readiness(request):
    """Verifies real PostgreSQL/DB and cache connectivity."""
    checks = {"database": "ok", "cache": "ok"}
    healthy = True

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:  # noqa: BLE001
        checks["database"] = "unavailable"
        healthy = False

    try:
        cache.set("_lhv2_health", "1", timeout=5)
        if cache.get("_lhv2_health") != "1":
            checks["cache"] = "unavailable"
            healthy = False
    except Exception:  # noqa: BLE001
        checks["cache"] = "unavailable"
        healthy = False

    return JsonResponse(
        {"status": "ready" if healthy else "degraded", "checks": checks},
        status=200 if healthy else 503,
    )
