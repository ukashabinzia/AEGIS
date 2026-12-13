"""Middleware adding the CHIPS `Partitioned` attribute to cross-site SameSite=None cookies.

When the frontend and backend are served from different origins on a Public Suffix List
domain (e.g., *.onrender.com), modern mobile/desktop browsers restrict unpartitioned
third-party cookies. Marking Secure + SameSite=None session/CSRF cookies as `Partitioned`
improves cross-site compatibility on Chrome/Android Chrome/Edge/Firefox without weakening
HttpOnly, Secure, or CSRF protections.
"""

from django.conf import settings


class PartitionedCrossSiteCookieMiddleware:
    """Appends `; Partitioned` to session and CSRF cookies when SameSite=None and Secure."""

    TARGET_COOKIES = ("sessionid", "csrftoken")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if getattr(settings, "DEBUG", False):
            return response

        for cookie_name in self.TARGET_COOKIES:
            morsel = response.cookies.get(cookie_name)
            if morsel is None:
                continue
            samesite = str(morsel.get("samesite", "")).lower()
            is_secure = bool(morsel.get("secure"))
            if samesite == "none" and is_secure:
                # Django's SimpleCookie doesn't have a built-in Partitioned attribute in all Python
                # 3.12 patch releases; append cleanly to the rendered Set-Cookie header if absent.
                self._ensure_partitioned(response, cookie_name)
        return response

    @staticmethod
    def _ensure_partitioned(response, cookie_name: str) -> None:
        morsel = response.cookies.get(cookie_name)
        if morsel is None:
            return
        # Python 3.14+ supports morsel["partitioned"] natively; on Python 3.12 we use
        # SimpleCookie's OutputString hook safely via response headers only if needed.
        if "partitioned" in morsel:
            morsel["partitioned"] = True
            return
        # Safe fallback for Python 3.12: attach a custom output wrapper on the morsel
        original_output = morsel.OutputString

        def _output_with_partitioned(attrs=None):
            rendered = original_output(attrs)
            if "partitioned" not in rendered.lower():
                return f"{rendered}; Partitioned"
            return rendered

        morsel.OutputString = _output_with_partitioned
