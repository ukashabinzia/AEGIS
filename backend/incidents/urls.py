from django.urls import path
from incidents.views import (
    IncidentDetailView,
    IncidentListCreateView,
    IncidentStatusUpdateView,
    RecommendationApproveView,
    RecommendationListView,
    RecommendationRejectView,
    TeamAssignmentCompleteView,
    TeamAssignmentListCreateView,
)

urlpatterns = [
    path("incidents/", IncidentListCreateView.as_view(), name="incident-list-create"),
    path("incidents/<uuid:pk>/", IncidentDetailView.as_view(), name="incident-detail"),
    path(
        "incidents/<uuid:pk>/status/",
        IncidentStatusUpdateView.as_view(),
        name="incident-status-update",
    ),
    path(
        "recommendations/",
        RecommendationListView.as_view(),
        name="recommendation-list",
    ),
    path(
        "recommendations/<uuid:pk>/approve/",
        RecommendationApproveView.as_view(),
        name="recommendation-approve",
    ),
    path(
        "recommendations/<uuid:pk>/reject/",
        RecommendationRejectView.as_view(),
        name="recommendation-reject",
    ),
    path(
        "assignments/",
        TeamAssignmentListCreateView.as_view(),
        name="assignment-list-create",
    ),
    path(
        "assignments/<uuid:pk>/complete/",
        TeamAssignmentCompleteView.as_view(),
        name="assignment-complete",
    ),
]
