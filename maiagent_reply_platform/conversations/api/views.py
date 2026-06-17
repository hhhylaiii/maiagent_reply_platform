from __future__ import annotations

from rest_framework import status
from rest_framework.decorators import action
from rest_framework.mixins import CreateModelMixin
from rest_framework.mixins import ListModelMixin
from rest_framework.mixins import RetrieveModelMixin
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.tasks import generate_ai_reply

from .serializers import ConversationCreateSerializer
from .serializers import ConversationSerializer
from .serializers import MessageCreateSerializer


class ConversationViewSet(
    CreateModelMixin,
    RetrieveModelMixin,
    ListModelMixin,
    GenericViewSet,
):
    """Submit queries, poll replies, and add follow-up turns.

    Scoped to the authenticated user: a conversation owned by another user is
    invisible (404 on retrieve), not forbidden.
    """

    permission_classes = [IsAuthenticated]
    serializer_class = ConversationSerializer
    lookup_field = "pk"

    def get_queryset(self):
        queryset = (
            Conversation.objects.filter(user=self.request.user)
            .select_related("scenario", "user")
            .prefetch_related("messages")
        )
        status_param = self.request.query_params.get("status")
        if status_param:
            queryset = queryset.filter(status=status_param)
        scenario_param = self.request.query_params.get("scenario")
        if scenario_param:
            queryset = queryset.filter(scenario__slug=scenario_param)
        return queryset

    def get_serializer_class(self):
        if self.action == "create":
            return ConversationCreateSerializer
        return ConversationSerializer

    def create(self, request, *args, **kwargs):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        scenario = serializer.validated_data.get("scenario") or self._default_scenario()

        conversation = Conversation.objects.create(user=request.user, scenario=scenario)
        message = Message.objects.create(
            conversation=conversation,
            role=Role.USER,
            content=serializer.validated_data["message"],
        )

        # Serialize the pending state BEFORE enqueuing: under eager Celery the task
        # runs inline, so capturing the response first mirrors real async behavior.
        data = ConversationSerializer(
            conversation,
            context=self.get_serializer_context(),
        ).data
        generate_ai_reply.delay(str(conversation.id), message.id)
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def messages(self, request, pk=None):
        conversation = self.get_object()
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        message = Message.objects.create(
            conversation=conversation,
            role=Role.USER,
            content=serializer.validated_data["content"],
        )
        conversation.status = Status.PENDING
        conversation.error_detail = ""
        conversation.save(update_fields=["status", "error_detail", "updated_at"])

        data = ConversationSerializer(
            conversation,
            context=self.get_serializer_context(),
        ).data
        generate_ai_reply.delay(str(conversation.id), message.id)
        return Response(data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _default_scenario() -> Scenario:
        return Scenario.objects.get(is_default=True, is_active=True)
