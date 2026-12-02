from django.urls import path
from synchronization.views import SyncBatchView

urlpatterns = [
    path("sync/batch/", SyncBatchView.as_view(), name="sync-batch"),
]
