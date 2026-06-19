from __future__ import annotations

import pytest
from django.db import connection
from rest_framework import status
from rest_framework.test import APIClient

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

GIN_INDEX_NAME = "message_search_vector_gin"

LIST_URL = "/api/conversations/"
PAGE_SIZE = 20
# SC-006: the platform must stay responsive at ~10,000 conversations.
BULK_SIZE = 10_000
# Bound on the queries the first page may cost: pagination COUNT + the page
# SELECT (select_related scenario+user) + the messages prefetch, with a little
# slack. The point is that it is CONSTANT regardless of BULK_SIZE — an N+1
# regression would scale with the page size and blow past this.
MAX_QUERIES = 5


def test_list_first_page_is_bounded_at_scale(django_assert_max_num_queries):
    """The first conversations page stays cheap at 10k rows (no N+1).

    Validates the ``select_related``/``prefetch_related`` + indexing strategy
    from research.md Decision 6 and closes analysis gap G1. Uses ``bulk_create``
    so seeding the dataset itself does not dominate the test.
    """
    user = UserFactory()
    scenario = Scenario.objects.get(slug="default")
    Conversation.objects.bulk_create(
        [Conversation(user=user, scenario=scenario) for _ in range(BULK_SIZE)],
    )

    client = APIClient()
    client.force_authenticate(user=user)

    with django_assert_max_num_queries(MAX_QUERIES):
        response = client.get(LIST_URL)

    assert response.status_code == status.HTTP_200_OK
    body = response.json()
    assert body["count"] == BULK_SIZE
    assert len(body["results"]) == PAGE_SIZE


def test_message_search_uses_gin_index():
    """Message full-text search is served by the GIN index, not a seq scan.

    Closes issue #16's acceptance criterion ("EXPLAIN confirms GIN index"):
    with sequential scans discouraged, the planner must be *able* to use the
    search_vector GIN index for the tsvector match — its name appears in the
    plan. bulk_create still fires the BEFORE INSERT trigger, so the rows have a
    populated search_vector.
    """
    conversation = ConversationFactory()
    Message.objects.bulk_create(
        [
            Message(
                conversation=conversation,
                role=Role.USER,
                content=f"客戶詢問退款流程與物流進度 編號 {i}",
            )
            for i in range(500)
        ],
    )

    with connection.cursor() as cursor:
        # SET LOCAL is scoped to the test's transaction and rolled back after.
        cursor.execute("SET LOCAL enable_seqscan = off")
        cursor.execute(
            "EXPLAIN SELECT id FROM conversations_message "
            "WHERE search_vector @@ plainto_tsquery('chinese', %s)",
            ["退款"],
        )
        plan = "\n".join(row[0] for row in cursor.fetchall())

    assert GIN_INDEX_NAME in plan
