from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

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
