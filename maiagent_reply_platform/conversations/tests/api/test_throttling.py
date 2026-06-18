from __future__ import annotations

from unittest import mock

import pytest
from django.conf import settings as dj_settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Scenario

pytestmark = pytest.mark.django_db

LIST_URL = "/api/conversations/"


@pytest.fixture(autouse=True)
def _clear_throttle_cache():
    # Throttle history lives in the cache and would otherwise leak across tests.
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def set_throttle_rates(monkeypatch):
    """Force the scoped throttle rates for a test.

    ``override_settings(REST_FRAMEWORK=...)`` is unreliable here because DRF binds
    ``SimpleRateThrottle.THROTTLE_RATES`` as a class attribute at import time, so a
    settings reload does not update the effective rate. Patching the class attribute
    directly is deterministic, and ``monkeypatch`` restores it after the test.
    """

    def _set(*, submit: str = "2/min", read: str = "120/min") -> None:
        monkeypatch.setattr(
            SimpleRateThrottle,
            "THROTTLE_RATES",
            {"conversation_submit": submit, "conversation_read": read},
        )
        cache.clear()

    return _set


@pytest.fixture
def client(user) -> APIClient:
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def default_scenario():
    return Scenario.objects.get(slug="default")


class TestSubmitThrottling:
    def test_returns_429_once_submit_rate_is_exceeded(
        self,
        client,
        default_scenario,
        set_throttle_rates,
    ):
        set_throttle_rates(submit="2/min")

        first = client.post(LIST_URL, {"message": "1"}, format="json")
        second = client.post(LIST_URL, {"message": "2"}, format="json")
        third = client.post(LIST_URL, {"message": "3"}, format="json")

        assert first.status_code == status.HTTP_201_CREATED
        assert second.status_code == status.HTTP_201_CREATED
        assert third.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        # 429 must tell the client when to retry.
        assert "Retry-After" in third.headers

    def test_throttled_request_creates_no_conversation_and_enqueues_no_task(
        self,
        client,
        default_scenario,
        set_throttle_rates,
    ):
        set_throttle_rates(submit="1/min")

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
        set_throttle_rates,
    ):
        # A generous limit lets the initial conversation be created cleanly.
        set_throttle_rates(submit="100/min")
        created = client.post(LIST_URL, {"message": "hi"}, format="json")
        conversation_id = created.json()["id"]
        messages_url = f"{LIST_URL}{conversation_id}/messages/"

        # Tighten to a single submit, then exhaust it on the create path so the
        # follow-up message (same scope) is rejected.
        set_throttle_rates(submit="1/min")
        client.post(LIST_URL, {"message": "another"}, format="json")
        follow_up = client.post(messages_url, {"content": "more"}, format="json")

        assert follow_up.status_code == status.HTTP_429_TOO_MANY_REQUESTS


class TestReadThrottling:
    def test_reads_use_a_separate_scope_from_submits(
        self,
        client,
        default_scenario,
        set_throttle_rates,
    ):
        set_throttle_rates(submit="1/min", read="120/min")

        client.post(LIST_URL, {"message": "fill the submit bucket"}, format="json")
        # The submit bucket is now exhausted, but reads have their own scope.
        listing = client.get(LIST_URL)

        assert listing.status_code == status.HTTP_200_OK


class TestThrottleConfiguration:
    def test_default_rates_are_present(self):
        rates = dj_settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
        assert rates["conversation_submit"] == "30/min"
        assert rates["conversation_read"] == "120/min"
