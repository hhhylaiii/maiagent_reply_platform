from __future__ import annotations

from django.db import transaction
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.mixins import CreateModelMixin
from rest_framework.mixins import DestroyModelMixin
from rest_framework.mixins import ListModelMixin
from rest_framework.mixins import RetrieveModelMixin
from rest_framework.mixins import UpdateModelMixin
from rest_framework.permissions import IsAdminUser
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
from .serializers import ConversationListSerializer
from .serializers import ConversationSerializer
from .serializers import MessageCreateSerializer
from .serializers import ScenarioSerializer
from .serializers import ScenarioWriteSerializer
from .throttling import ConversationReadThrottle
from .throttling import ConversationSubmitBurstThrottle
from .throttling import ConversationSubmitSustainedThrottle


class NoDefaultScenarioError(APIException):
    """Raised when a query omits a scenario and no active default is configured.

    A server-side misconfiguration (not client error), so it surfaces as 503
    rather than a 500 traceback.
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "No default scenario is configured."
    default_code = "no_default_scenario"


class ConversationViewSet(
    CreateModelMixin,
    RetrieveModelMixin,
    ListModelMixin,
    DestroyModelMixin,
    GenericViewSet,
):
    """Submit queries, poll replies, add follow-up turns, and delete.

    Scoped to the authenticated user: a conversation owned by another user is
    invisible (404 on retrieve or delete), not forbidden. Deletion is a hard
    delete and cascades to the conversation's messages (issue #38).
    """

    permission_classes = [IsAuthenticated]
    serializer_class = ConversationSerializer
    lookup_field = "pk"

    # Submit actions enqueue a paid external AI call, so they carry both a
    # per-minute burst cap and a per-hour sustained cap; reads get a looser cap.
    SUBMIT_ACTIONS = frozenset({"create", "messages"})
    SUBMIT_THROTTLES = (
        ConversationSubmitBurstThrottle,
        ConversationSubmitSustainedThrottle,
    )
    READ_THROTTLES = (ConversationReadThrottle,)

    def get_throttles(self):
        throttles = (
            self.SUBMIT_THROTTLES
            if self.action in self.SUBMIT_ACTIONS
            else self.READ_THROTTLES
        )
        return [throttle() for throttle in throttles]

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
        if self.action == "list":
            # The sidebar only needs a summary; skip the full messages payload.
            return ConversationListSerializer
        return ConversationSerializer

    def create(self, request, *args, **kwargs):
        serializer = ConversationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        scenario = serializer.validated_data.get("scenario") or self._default_scenario()

        with transaction.atomic():
            conversation = Conversation.objects.create(
                user=request.user,
                scenario=scenario,
            )
            message = Message.objects.create(
                conversation=conversation,
                role=Role.USER,
                content=serializer.validated_data["message"],
            )
            self._enqueue_reply(conversation.id, message.id)

        # Serialized after the (atomic) write but before the reply lands, so the
        # response reports the pending acknowledgement the client polls on.
        data = ConversationSerializer(
            conversation,
            context=self.get_serializer_context(),
        ).data
        return Response(data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def messages(self, request, pk=None):
        conversation = self.get_object()
        serializer = MessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        with transaction.atomic():
            message = Message.objects.create(
                conversation=conversation,
                role=Role.USER,
                content=serializer.validated_data["content"],
            )
            conversation.status = Status.PENDING
            conversation.error_detail = ""
            conversation.save(update_fields=["status", "error_detail", "updated_at"])
            self._enqueue_reply(conversation.id, message.id)

        data = ConversationSerializer(
            conversation,
            context=self.get_serializer_context(),
        ).data
        return Response(data, status=status.HTTP_201_CREATED)

    @staticmethod
    def _enqueue_reply(conversation_id, message_id) -> None:
        """Enqueue reply generation only after the surrounding write commits.

        ``on_commit`` prevents a worker from dequeuing before the conversation and
        message rows are visible (avoids a commit/enqueue race).
        """
        transaction.on_commit(
            lambda: generate_ai_reply.delay(str(conversation_id), message_id),
        )

    @staticmethod
    def _default_scenario() -> Scenario:
        try:
            return Scenario.objects.get(is_default=True, is_active=True)
        except Scenario.DoesNotExist as exc:
            raise NoDefaultScenarioError from exc


class ScenarioViewSet(
    CreateModelMixin,
    RetrieveModelMixin,
    ListModelMixin,
    UpdateModelMixin,
    GenericViewSet,
):
    """Manage reply scenarios (FR-011, FR-013).

    Reads are open to any authenticated user; writes are staff-only. The list
    surfaces active scenarios only, while retrieve/update can reach an inactive
    one by slug so staff can reactivate it. Listing returns a plain array (no
    pagination) per the contract.
    """

    lookup_field = "slug"
    pagination_class = None

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update"):
            return [IsAdminUser()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return ScenarioWriteSerializer
        return ScenarioSerializer

    def get_queryset(self):
        queryset = Scenario.objects.all()
        if self.action == "list":
            queryset = queryset.filter(is_active=True)
        return queryset

    def create(self, request, *args, **kwargs):
        write = self.get_serializer(data=request.data)
        write.is_valid(raise_exception=True)
        scenario = write.save()
        read = ScenarioSerializer(scenario, context=self.get_serializer_context())
        return Response(read.data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        instance = self.get_object()
        write = self.get_serializer(instance, data=request.data, partial=partial)
        write.is_valid(raise_exception=True)
        scenario = write.save()
        read = ScenarioSerializer(scenario, context=self.get_serializer_context())
        return Response(read.data)
