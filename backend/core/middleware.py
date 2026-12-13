"""Middleware adding the CHIPS `Partitioned` attribute to cross-site SameSite=None cookies.

When the frontend and backend are served from different origins on a Public Suffix List
domain (e.g., *.onrender.com), modern mobile/desktop browsers restrict unpartitioned
third-party cookies. Marking Secure + SameSite=None session/CSRF cookies as `Partitioned`
improves cross-site compatibility on Chrome/Android Chrome/Edge/Firefox without weakening
HttpOnly, Secure, or CSRF protections.
"""

import logging
from django.conf import settings

logger = logging.getLogger("core")


class PartitionedCrossSiteCookieMiddleware:
    """Appends `; Partitioned` to session and CSRF cookies when SameSite=None and Secure."""

    TARGET_COOKIES = ("sessionid", "csrftoken")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if getattr(settings, "DEBUG", False):
            return response

        try:
            cookies = getattr(response, "cookies", None)
            if not cookies:
                return response
            for cookie_name in self.TARGET_COOKIES:
                morsel = cookies.get(cookie_name)
                if morsel is None:
                    continue
                samesite = str(morsel.get("samesite", "")).lower()
                is_secure = bool(morsel.get("secure"))
                if samesite == "none" and is_secure:
                    self._ensure_partitioned(morsel)
        except Exception as exc:
            logger.warning(
                "partitioned_cookie_middleware_warning exc_type=%s",
                exc.__class__.__name__,
            )
        return response

    @staticmethod
    def _ensure_partitioned(morsel) -> None:
        if "partitioned" in morsel:
            morsel["partitioned"] = True
            return
        if getattr(morsel, "_aegis_partitioned_wrapped", False):
            return
        original_output = morsel.OutputString

        def _output_with_partitioned(attrs=None):
            rendered = original_output(attrs)
            if "partitioned" not in rendered.lower():
                return f"{rendered}; Partitioned"
            return rendered

        morsel.OutputString = _output_with_partitioned
        morsel._aegis_partitioned_wrapped = True
