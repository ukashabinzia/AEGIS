from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from synchronization.serializers import SyncBatchRequestSerializer
from synchronization.services import process_sync_batch


class SyncBatchView(APIView):
    """POST /api/v1/sync/batch/ — transactional idempotent offline message ingestion."""

    def post(self, request):
        serializer = SyncBatchRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        auth_user = request.user if request.user and request.user.is_authenticated else None
        batch_result = process_sync_batch(
            serializer.validated_data["messages"],
            authenticated_user=auth_user,
        )
        return Response(batch_result, status=status.HTTP_200_OK)
