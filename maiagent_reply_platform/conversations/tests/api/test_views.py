from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.conversations.tests.factories import MessageFactory
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory
from maiagent_reply_platform.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

LIST_URL = "/api/conversations/"
MAX_MESSAGE_LENGTH = 4000


def _detail_url(conversation_id) -> str:
    return f"/api/conversations/{conversation_id}/"


def _messages_url(conversation_id) -> str:
    return f"/api/conversations/{conversation_id}/messages/"


@pytest.fixture
def client(user) -> APIClient:
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def default_scenario():
    # The default scenario is seeded by migration 0002; reuse it rather than
    # creating a duplicate slug.
    return Scenario.objects.get(slug="default")


class TestSubmitQuery:
    def test_valid_submission_returns_pending_with_user_message(
        self,
        client,
        default_scenario,
        django_capture_on_commit_callbacks,
    ):
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(LIST_URL, {"message": "hi there"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        # Response captured the pending acknowledgement before the reply landed.
        assert body["status"] == Status.PENDING
        assert [m["role"] for m in body["messages"]] == [Role.USER]
        assert body["messages"][0]["content"] == "hi there"
        # The reply task ran on commit: conversation is now completed.
        conversation = Conversation.objects.get(id=body["id"])
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1

    def test_omitting_scenario_applies_default(self, client, default_scenario):
        response = client.post(LIST_URL, {"message": "hi"}, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["scenario"] == "default"

    def test_explicit_null_scenario_applies_default(self, client, default_scenario):
        response = client.post(
            LIST_URL,
            {"message": "hi", "scenario": None},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["scenario"] == "default"

    def test_explicit_active_scenario_is_used(self, client, default_scenario):
        ScenarioFactory(slug="support", is_active=True)

        response = client.post(
            LIST_URL,
            {"message": "hi", "scenario": "support"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        assert response.json()["scenario"] == "support"

    def test_empty_message_is_rejected_and_creates_nothing(
        self,
        client,
        default_scenario,
    ):
        response = client.post(LIST_URL, {"message": ""}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Conversation.objects.count() == 0

    def test_oversized_message_is_rejected(self, client, default_scenario):
        response = client.post(
            LIST_URL,
            {"message": "x" * (MAX_MESSAGE_LENGTH + 1)},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Conversation.objects.count() == 0

    def test_unknown_scenario_is_rejected(self, client, default_scenario):
        response = client.post(
            LIST_URL,
            {"message": "hi", "scenario": "does-not-exist"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert Conversation.objects.count() == 0

    def test_inactive_scenario_is_rejected(self, client, default_scenario):
        ScenarioFactory(slug="archived", is_active=False)

        response = client.post(
            LIST_URL,
            {"message": "hi", "scenario": "archived"},
            format="json",
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_missing_default_scenario_returns_503(self, client):
        # Disable the seeded default so no active default remains.
        Scenario.objects.filter(is_default=True).update(
            is_default=False,
            is_active=False,
        )

        response = client.post(LIST_URL, {"message": "hi"}, format="json")

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert Conversation.objects.count() == 0


class TestRetrieveConversation:
    def test_retrieve_own_conversation_returns_messages_and_status(
        self,
        client,
        user,
    ):
        conversation = ConversationFactory(user=user, status=Status.COMPLETED)
        MessageFactory(conversation=conversation, role=Role.USER, content="q")
        MessageFactory(conversation=conversation, role=Role.ASSISTANT, content="a")

        response = client.get(_detail_url(conversation.id))

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert body["status"] == Status.COMPLETED
        assert [m["role"] for m in body["messages"]] == [Role.USER, Role.ASSISTANT]

    def test_error_detail_is_never_exposed(self, client, user):
        conversation = ConversationFactory(
            user=user,
            status=Status.FAILED,
            error_detail="secret internal trace",
        )

        response = client.get(_detail_url(conversation.id))

        assert response.status_code == status.HTTP_200_OK
        assert "error_detail" not in response.json()

    def test_unauthenticated_request_is_rejected(self):
        conversation = ConversationFactory()

        response = APIClient().get(_detail_url(conversation.id))

        # Session-first auth yields 403; token auth would yield 401 — accept either.
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_other_users_conversation_is_not_found(self, client):
        others = ConversationFactory(user=UserFactory())

        response = client.get(_detail_url(others.id))

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_list_returns_paginated_envelope(self, client, user):
        ConversationFactory(user=user)

        response = client.get(LIST_URL)

        assert response.status_code == status.HTTP_200_OK
        body = response.json()
        assert set(body) >= {"count", "next", "previous", "results"}


class TestListFilters:
    """The list endpoint supports filtering by status and scenario slug
    (contract query params; backs staff oversight in US2)."""

    def test_filter_by_status(self, client, user):
        ConversationFactory(user=user, status=Status.COMPLETED)
        ConversationFactory(user=user, status=Status.FAILED)

        response = client.get(LIST_URL, {"status": Status.COMPLETED})

        assert response.status_code == status.HTTP_200_OK
        results = response.json()["results"]
        assert len(results) == 1
        assert results[0]["status"] == Status.COMPLETED

    def test_filter_by_scenario_slug(self, client, user):
        alpha = ScenarioFactory(slug="alpha")
        beta = ScenarioFactory(slug="beta")
        ConversationFactory(user=user, scenario=alpha)
        ConversationFactory(user=user, scenario=beta)

        response = client.get(LIST_URL, {"scenario": "alpha"})

        assert response.status_code == status.HTTP_200_OK
        results = response.json()["results"]
        assert len(results) == 1
        assert results[0]["scenario"] == "alpha"


class TestListSummarySerializer:
    """The list endpoint returns a lightweight summary per conversation:
    it drops the full ``messages`` array and instead carries a derived title,
    a last-message preview, and a message count so the sidebar stays cheap
    (issue #36 lightweight list serializer)."""

    def test_list_item_omits_full_messages_array(self, client, user):
        conversation = ConversationFactory(user=user)
        MessageFactory(conversation=conversation, role=Role.USER, content="hello")

        response = client.get(LIST_URL)

        assert response.status_code == status.HTTP_200_OK
        item = response.json()["results"][0]
        assert "messages" not in item

    def test_list_item_exposes_summary_fields(self, client, user):
        conversation = ConversationFactory(user=user, status=Status.COMPLETED)
        MessageFactory(conversation=conversation, role=Role.USER, content="a question")
        MessageFactory(
            conversation=conversation,
            role=Role.ASSISTANT,
            content="an answer",
        )

        expected_count = conversation.messages.count()

        item = client.get(LIST_URL).json()["results"][0]

        assert item["status"] == Status.COMPLETED
        assert item["message_count"] == expected_count
        # Title is derived from the first user turn.
        assert item["title"] == "a question"
        # Preview is taken from the most recent turn.
        assert item["last_message_preview"] == "an answer"

    def test_title_truncates_long_first_user_message(self, client, user):
        conversation = ConversationFactory(user=user)
        long_text = "x" * 200
        MessageFactory(conversation=conversation, role=Role.USER, content=long_text)

        title = client.get(LIST_URL).json()["results"][0]["title"]

        assert len(title) < len(long_text)
        assert title.startswith("x")

    def test_summary_handles_conversation_without_messages(self, client, user):
        ConversationFactory(user=user)

        item = client.get(LIST_URL).json()["results"][0]

        assert item["message_count"] == 0
        assert item["title"] == ""
        assert item["last_message_preview"] == ""


class TestDeleteConversation:
    """Hard-delete a conversation (issue #38). Ownership is enforced by the
    queryset, so another user's conversation is invisible (404), and deletion
    cascades to the conversation's messages."""

    def test_owner_deletes_conversation_returns_204_and_removes_row(
        self,
        client,
        user,
    ):
        conversation = ConversationFactory(user=user)

        response = client.delete(_detail_url(conversation.id))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Conversation.objects.filter(id=conversation.id).exists()

    def test_delete_cascades_to_messages(self, client, user):
        conversation = ConversationFactory(user=user)
        MessageFactory(conversation=conversation, role=Role.USER, content="q")
        MessageFactory(conversation=conversation, role=Role.ASSISTANT, content="a")

        response = client.delete(_detail_url(conversation.id))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert not Message.objects.filter(conversation_id=conversation.id).exists()

    def test_delete_other_users_conversation_is_not_found(self, client):
        others = ConversationFactory(user=UserFactory())

        response = client.delete(_detail_url(others.id))

        assert response.status_code == status.HTTP_404_NOT_FOUND
        # The other user's conversation must remain untouched.
        assert Conversation.objects.filter(id=others.id).exists()

    def test_delete_unknown_id_is_not_found(self, client):
        response = client.delete(_detail_url("00000000-0000-0000-0000-000000000000"))

        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_unauthenticated_delete_is_rejected(self):
        conversation = ConversationFactory()

        response = APIClient().delete(_detail_url(conversation.id))

        # Session-first auth yields 403; token auth would yield 401 — accept either.
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )
        assert Conversation.objects.filter(id=conversation.id).exists()


class TestFollowUpMessage:
    def test_follow_up_resets_status_and_appends_reply(
        self,
        client,
        user,
        default_scenario,
        django_capture_on_commit_callbacks,
    ):
        conversation = ConversationFactory(
            user=user,
            scenario=default_scenario,
            status=Status.COMPLETED,
        )
        MessageFactory(conversation=conversation, role=Role.USER, content="first")

        with django_capture_on_commit_callbacks(execute=True):
            response = client.post(
                _messages_url(conversation.id),
                {"content": "a follow-up"},
                format="json",
            )

        assert response.status_code == status.HTTP_201_CREATED
        # Response captured the reset pending state before the reply landed.
        assert response.json()["status"] == Status.PENDING
        conversation.refresh_from_db()
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1

    def test_follow_up_on_other_users_conversation_is_not_found(self, client):
        others = ConversationFactory(user=UserFactory())

        response = client.post(
            _messages_url(others.id),
            {"content": "hi"},
            format="json",
        )

        assert response.status_code == status.HTTP_404_NOT_FOUND
