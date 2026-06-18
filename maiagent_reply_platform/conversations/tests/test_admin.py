from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse

from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.conversations.tests.factories import MessageFactory
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory
from maiagent_reply_platform.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

CHANGELIST_URL = "admin:conversations_conversation_changelist"
CHANGE_URL = "admin:conversations_conversation_change"


class TestConversationAdmin:
    def test_changelist_loads(self, admin_client):
        """Staff can open the conversation changelist."""
        ConversationFactory.create_batch(3)

        response = admin_client.get(reverse(CHANGELIST_URL))

        assert response.status_code == HTTPStatus.OK

    def test_list_filter_by_status(self, admin_client):
        """Filtering by status narrows the changelist to matching rows."""
        completed = ConversationFactory.create(status=Status.COMPLETED)
        ConversationFactory.create(status=Status.PENDING)

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"status__exact": Status.COMPLETED},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [completed]

    def test_list_filter_by_scenario(self, admin_client):
        """Filtering by scenario narrows the changelist to matching rows."""
        scenario = ScenarioFactory.create()
        target = ConversationFactory.create(scenario=scenario)
        ConversationFactory.create()

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"scenario__id__exact": scenario.pk},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [target]

    def test_search_by_user_email(self, admin_client):
        """Searching by user email returns only the owning conversation."""
        owner = UserFactory.create(email="needle@example.com")
        target = ConversationFactory.create(user=owner)
        ConversationFactory.create()

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "needle@example.com"},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [target]

    def test_search_by_message_content(self, admin_client):
        """Searching by message content returns the parent conversation."""
        target = ConversationFactory.create()
        MessageFactory.create(
            conversation=target,
            role=Role.USER,
            content="a very distinctive needle phrase",
        )
        ConversationFactory.create()

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "distinctive needle phrase"},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [target]

    def test_change_view_shows_inline_messages(self, admin_client):
        """The change view renders the full turn history inline."""
        conversation = ConversationFactory.create(status=Status.COMPLETED)
        MessageFactory.create(
            conversation=conversation,
            role=Role.USER,
            content="the original question",
        )
        MessageFactory.create(
            conversation=conversation,
            role=Role.ASSISTANT,
            content="the generated answer",
        )

        response = admin_client.get(
            reverse(CHANGE_URL, kwargs={"object_id": conversation.pk}),
        )

        assert response.status_code == HTTPStatus.OK
        content = response.content.decode()
        assert "the original question" in content
        assert "the generated answer" in content
