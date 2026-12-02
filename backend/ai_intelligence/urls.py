from django.urls import path
from ai_intelligence.views import (
    AIOperationalOverviewView,
    AIStatusView,
    IncidentAIAnalysesListView,
    IncidentAIAnalyzeView,
)

urlpatterns = [
    path("status/", AIStatusView.as_view(), name="ai-status"),
    path("overview/", AIOperationalOverviewView.as_view(), name="ai-overview"),
    path(
        "incidents/<uuid:incident_id>/analyze/",
        IncidentAIAnalyzeView.as_view(),
        name="ai-incident-analyze",
    ),
    path(
        "incidents/<uuid:incident_id>/analyses/",
        IncidentAIAnalysesListView.as_view(),
        name="ai-incident-analyses",
    ),
]
