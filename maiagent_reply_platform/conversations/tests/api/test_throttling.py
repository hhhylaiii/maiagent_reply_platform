from __future__ import annotations

from unittest import mock

import pytest
from django.conf import settings as dj_settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Scenario

pytestmark = pytest.mark.django_db

LIST_URL = "/api/conversations/"

# A rate high enough that a layer never trips in a given test, so each test can
# isolate the one cap it is exercising.
UNLIMITED = "10000/min"


def _throttles(
    *,
    burst: str = UNLIMITED,
    sustained: str = UNLIMITED,
    read: str = UNLIMITED,
    premium_burst: str | None = None,
) -> dict:
    burst_tiers = {"default": burst}
    if premium_burst is not None:
        burst_tiers["premium"] = premium_burst
    return {
        "conversation_submit_burst": burst_tiers,
        "conversation_submit_sustained": {"default": sustained},
        "conversation_read": {"default": read},
    }


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    # Throttle history lives in the cache and would otherwise leak across tests.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def client(user) -> APIClient:
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def default_scenario():
    return Scenario.objects.get(slug="default")


class TestSubmitThrottling:
    def test_burst_cap_returns_429_with_retry_after(
        self,
        client,
        default_scenario,
        settings,
    ):
        settings.CONVERSATION_THROTTLES = _throttles(burst="2/min")

        first = client.post(LIST_URL, {"message": "1"}, format="json")
        second = client.post(LIST_URL, {"message": "2"}, format="json")
        third = client.post(LIST_URL, {"message": "3"}, format="json")

        assert first.status_code == status.HTTP_201_CREATED
        assert second.status_code == status.HTTP_201_CREATED
        assert third.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        # 429 must tell the client when to retry.
        assert "Retry-After" in third.headers

    def test_sustained_cap_trips_independently_of_burst(
        self,
        client,
        default_scenario,
        settings,
    ):
        # Burst is wide open; only the per-hour sustained cap should bite.
        settings.CONVERSATION_THROTTLES = _throttles(sustained="2/hour")

        client.post(LIST_URL, {"message": "1"}, format="json")
        client.post(LIST_URL, {"message": "2"}, format="json")
        third = client.post(LIST_URL, {"message": "3"}, format="json")

        assert third.status_code == status.HTTP_429_TOO_MANY_REQUESTS

    def test_throttled_request_creates_no_conversation_and_enqueues_no_task(
        self,
        client,
        default_scenario,
        settings,
    ):
        settings.CONVERSATION_THROTTLES = _throttles(burst="1/min")

        client.post(LIST_URL, {"message": "first"}, format="json")
        count_before = Conversation.objects.count()

        with mock.patch(
            "maiagent_reply_platform.conversations.api.views.generate_ai_reply.delay",
        ) as delay:
            blocked = client.post(LIST_URL, {"message": "second"}, format="json")

        assert blocked.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert Conversation.objects.count() == count_before
        delay.assert_not_called()

    def test_follow_up_messages_share_the_submit_scope(
        self,
        client,
        default_scenario,
        settings,
    ):
        # Create the conversation under a generous cap first.
        settings.CONVERSATION_THROTTLES = _throttles(burst="100/min")
        created = client.post(LIST_URL, {"message": "hi"}, format="json")
        conversation_id = created.json()["id"]
        messages_url = f"{LIST_URL}{conversation_id}/messages/"

        # Tighten the burst cap, exhaust it on the create path, then the follow-up
        # message (same submit scope) is rejected.
        settings.CONVERSATION_THROTTLES = _throttles(burst="1/min")
        client.post(LIST_URL, {"message": "another"}, format="json")
        follow_up = client.post(messages_url, {"content": "more"}, format="json")

        assert follow_up.status_code == status.HTTP_429_TOO_MANY_REQUESTS


class TestReadThrottling:
    def test_reads_use_a_separate_scope_from_submits(
        self,
        client,
        default_scenario,
        settings,
    ):
        settings.CONVERSATION_THROTTLES = _throttles(burst="1/min", read="120/min")

        client.post(LIST_URL, {"message": "fill the submit bucket"}, format="json")
        # The submit bucket is now exhausted, but reads have their own scope.
        listing = client.get(LIST_URL)

        assert listing.status_code == status.HTTP_200_OK


class TestTieredThrottling:
    def test_premium_tier_gets_a_higher_limit(
        self,
        client,
        user,
        default_scenario,
        settings,
    ):
        # Default users get 1/min; premium users get 5/min.
        config = _throttles(burst="1/min", premium_burst="5/min")
        settings.CONVERSATION_THROTTLES = config
        # The tier seam reads ``throttle_tier`` off the authenticated user.
        user.throttle_tier = "premium"

        first = client.post(LIST_URL, {"message": "1"}, format="json")
        second = client.post(LIST_URL, {"message": "2"}, format="json")

        # A default user would already be blocked on the second request.
        assert first.status_code == status.HTTP_201_CREATED
        assert second.status_code == status.HTTP_201_CREATED


class TestThrottleConfiguration:
    def test_default_rates_are_present(self):
        throttles = dj_settings.CONVERSATION_THROTTLES
        assert throttles["conversation_submit_burst"]["default"] == "10/min"
        assert throttles["conversation_submit_sustained"]["default"] == "100/hour"
        assert throttles["conversation_read"]["default"] == "120/min"
