from django.conf import settings
from django.db import connection
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response


@api_view(["GET"])
def health_check(request):
    """Return backend liveness, database connectivity, and service version."""
    db_ok = True
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        db_ok = False

    http_status = status.HTTP_200_OK if db_ok else status.HTTP_503_SERVICE_UNAVAILABLE
    return Response(
        {
            "status": "ok" if db_ok else "degraded",
            "service": "aegis-backend",
            "version": settings.AEGIS_VERSION,
            "database": "connected" if db_ok else "unreachable",
            "server_time_utc": timezone.now().isoformat(),
        },
        status=http_status,
    )
