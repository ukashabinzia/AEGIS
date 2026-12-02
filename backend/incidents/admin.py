from django.contrib import admin
from incidents.models import (
    AIAnalysisRecord,
    Incident,
    IncidentReport,
    IncidentStatusHistory,
    RescueRecommendation,
)

admin.site.register(Incident)
admin.site.register(IncidentReport)
admin.site.register(IncidentStatusHistory)
admin.site.register(AIAnalysisRecord)
admin.site.register(RescueRecommendation)
