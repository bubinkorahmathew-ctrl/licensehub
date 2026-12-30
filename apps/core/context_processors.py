from django.conf import settings
from django.utils.translation import get_language


def branding(request):
    lang = get_language() or "en"
    return {
        "BRANDING": settings.BRANDING,
        "TEXT_DIR": "rtl" if lang.startswith("ar") else "ltr",
        "CURRENT_LANG": lang,
    }
