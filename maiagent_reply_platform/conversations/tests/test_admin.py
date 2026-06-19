from __future__ import annotations

import json
from http import HTTPStatus

import pytest
from django.urls import reverse

from maiagent_reply_platform.conversations.admin import ScenarioAdminForm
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

    def test_search_by_chinese_message_content(self, admin_client):
        """A Chinese keyword matches via zhparser segmentation (issue #16)."""
        target = ConversationFactory.create()
        MessageFactory.create(
            conversation=target,
            role=Role.USER,
            content="客戶抱怨產品延遲到貨非常不滿",
        )
        other = ConversationFactory.create()
        MessageFactory.create(
            conversation=other,
            role=Role.USER,
            content="今天天氣很好心情愉快",
        )

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "延遲"},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [target]

    def test_search_by_single_chinese_character(self, admin_client):
        """A single Chinese character matches via multi-segmentation (A+B)."""
        target = ConversationFactory.create()
        MessageFactory.create(
            conversation=target,
            role=Role.USER,
            content="申請退款並查詢進度",
        )
        other = ConversationFactory.create()
        MessageFactory.create(
            conversation=other,
            role=Role.USER,
            content="今天天氣晴朗適合出遊",
        )

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "退"},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [target]

    def test_search_orders_by_relevance(self, admin_client):
        """Conversations with stronger keyword matches rank first."""
        strong = ConversationFactory.create()
        MessageFactory.create(
            conversation=strong,
            content="退款 退款 退款 退款 退款 退款",
        )
        weak = ConversationFactory.create()
        MessageFactory.create(
            conversation=weak,
            content="關於退款的單次詢問與其他無關內容",
        )

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "退款"},
        )

        assert response.status_code == HTTPStatus.OK
        rows = list(response.context["cl"].queryset)
        assert rows == [strong, weak]

    def test_search_term_matches_only_once_per_conversation(self, admin_client):
        """Multiple matching messages do not duplicate the conversation row."""
        target = ConversationFactory.create()
        MessageFactory.create(conversation=target, content="客戶詢問退款")
        MessageFactory.create(conversation=target, content="再次確認退款進度")

        response = admin_client.get(
            reverse(CHANGELIST_URL),
            data={"q": "退款"},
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


class TestScenarioAdminForm:
    """The Scenario admin form must run the same routing boundary validation as
    the API, so staff editing routing weights cannot save a malformed block that
    would later degrade silently or break reply generation (issue #17, M1).
    """

    def _form(self, config: dict):
        return ScenarioAdminForm(
            data={
                "name": "Routed",
                "slug": "routed",
                "description": "",
                "config": json.dumps(config),
                "is_active": "on",
            },
        )

    def test_rejects_malformed_routing(self):
        form = self._form(
            {"routing": {"strategy": "weighted", "providers": [{"weight": 5}]}},
        )
        assert not form.is_valid()
        assert "config" in form.errors

    def test_accepts_valid_routing(self):
        form = self._form(
            {
                "routing": {
                    "strategy": "weighted",
                    "providers": [{"name": "gpt-4o", "weight": 90}],
                },
            },
        )
        assert form.is_valid(), form.errors
