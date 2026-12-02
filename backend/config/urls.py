"""Root URL configuration for AEGIS Backend."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/", include("core.urls")),
    path("api/v1/", include("incidents.urls")),
    path("api/v1/", include("responders.urls")),
    path("api/v1/", include("synchronization.urls")),
    path("api/v1/ai/", include("ai_intelligence.urls")),
]
