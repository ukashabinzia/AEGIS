from django.contrib import admin
from core.models import DisasterWarning, WeatherObservation

admin.site.register(WeatherObservation)
admin.site.register(DisasterWarning)
