from __future__ import annotations

import pytest
from rest_framework import status
from rest_framework.test import APIClient

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory
from maiagent_reply_platform.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

LIST_URL = "/api/scenarios/"


def _detail_url(slug: str) -> str:
    return f"/api/scenarios/{slug}/"


@pytest.fixture
def client(user) -> APIClient:
    api_client = APIClient()
    api_client.force_authenticate(user=user)
    return api_client


@pytest.fixture
def staff_client() -> APIClient:
    staff = UserFactory.create(is_staff=True)
    api_client = APIClient()
    api_client.force_authenticate(user=staff)
    return api_client


class TestListScenarios:
    def test_authenticated_user_can_list(self, client):
        ScenarioFactory.create(slug="support", is_active=True)
        response = client.get(LIST_URL)

        assert response.status_code == status.HTTP_200_OK
        # The contract returns a plain array (pagination disabled for scenarios).
        slugs = {item["slug"] for item in response.json()}
        assert "support" in slugs

    def test_list_excludes_inactive_scenarios(self, client):
        ScenarioFactory.create(slug="retired", is_active=False)
        response = client.get(LIST_URL)

        slugs = {item["slug"] for item in response.json()}
        assert "retired" not in slugs

    def test_unauthenticated_is_rejected(self):
        response = APIClient().get(LIST_URL)

        # Session-first auth yields 403; token auth would yield 401 — accept either.
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )


class TestRetrieveScenario:
    def test_retrieve_by_slug(self, client):
        ScenarioFactory.create(slug="sales")
        response = client.get(_detail_url("sales"))

        assert response.status_code == status.HTTP_200_OK
        assert response.json()["slug"] == "sales"

    def test_unknown_slug_returns_404(self, client):
        response = client.get(_detail_url("does-not-exist"))
        assert response.status_code == status.HTTP_404_NOT_FOUND


class TestCreateScenario:
    def test_staff_can_create(self, staff_client):
        latency = 150
        payload = {
            "name": "Support Bot",
            "slug": "support-bot",
            "description": "Handles support queries.",
            "config": {"model_name": "simulated-v1", "max_latency_ms": latency},
            "is_active": True,
        }
        response = staff_client.post(LIST_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        body = response.json()
        assert body["slug"] == "support-bot"
        assert body["config"]["model_name"] == "simulated-v1"
        # Read representation exposes timestamps (FR-011 / contract).
        assert "created_at" in body
        scenario = Scenario.objects.get(slug="support-bot")
        assert scenario.config["max_latency_ms"] == latency

    def test_non_staff_cannot_create(self, client):
        payload = {"name": "Nope", "slug": "nope"}
        response = client.post(LIST_URL, payload, format="json")

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert not Scenario.objects.filter(slug="nope").exists()

    def test_missing_required_fields_returns_400(self, staff_client):
        response = staff_client.post(LIST_URL, {"description": "x"}, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_creating_default_enforces_single_default(self, staff_client):
        first = ScenarioFactory.create(slug="first-default", is_default=True)
        payload = {
            "name": "Second Default",
            "slug": "second-default",
            "is_default": True,
        }
        response = staff_client.post(LIST_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        first.refresh_from_db()
        assert first.is_default is False
        assert Scenario.objects.filter(is_default=True).count() == 1
        assert Scenario.objects.get(is_default=True).slug == "second-default"


class TestUpdateScenario:
    def test_staff_can_patch_config(self, staff_client):
        new_latency = 500
        ScenarioFactory.create(slug="tunable", config={"max_latency_ms": 100})
        response = staff_client.patch(
            _detail_url("tunable"),
            {"config": {"max_latency_ms": new_latency}},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        scenario = Scenario.objects.get(slug="tunable")
        assert scenario.config["max_latency_ms"] == new_latency

    def test_non_staff_cannot_patch(self, client):
        original_latency = 100
        ScenarioFactory.create(
            slug="locked",
            config={"max_latency_ms": original_latency},
        )
        response = client.patch(
            _detail_url("locked"),
            {"config": {"max_latency_ms": 999}},
            format="json",
        )

        assert response.status_code == status.HTTP_403_FORBIDDEN
        scenario = Scenario.objects.get(slug="locked")
        assert scenario.config["max_latency_ms"] == original_latency


class TestScenarioConfigValidation:
    def test_valid_known_keys_are_accepted(self, staff_client):
        payload = {
            "name": "Valid Config",
            "slug": "valid-config",
            "config": {
                "system_prompt": "Be concise.",
                "model_name": "simulated-v1",
                "max_latency_ms": 250,
                "simulate_latency": True,
                "force_failure": False,
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_non_object_config_is_rejected(self, staff_client):
        payload = {"name": "Bad", "slug": "bad", "config": "not-an-object"}
        response = staff_client.post(LIST_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "config" in response.json()

    def test_wrong_type_on_known_key_is_rejected(self, staff_client):
        payload = {
            "name": "Bad Prompt",
            "slug": "bad-prompt",
            "config": {"system_prompt": 123},
        }
        response = staff_client.post(LIST_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "config" in response.json()

    def test_non_integer_latency_is_rejected(self, staff_client):
        payload = {
            "name": "Bad Latency",
            "slug": "bad-latency",
            "config": {"max_latency_ms": "fast"},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_boolean_latency_is_rejected(self, staff_client):
        # bool is a subclass of int, so it must be rejected explicitly.
        payload = {
            "name": "Bool Latency",
            "slug": "bool-latency",
            "config": {"max_latency_ms": True},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_out_of_range_latency_is_rejected(self, staff_client):
        payload = {
            "name": "Slow",
            "slug": "slow",
            "config": {"max_latency_ms": 10_000_000},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_oversized_config_is_rejected(self, staff_client):
        payload = {
            "name": "Huge",
            "slug": "huge",
            "config": {"system_prompt": "x" * 20_000},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_unknown_keys_are_allowed(self, staff_client):
        # Forward-compatible extension point for additional config keys.
        payload = {
            "name": "Future",
            "slug": "future",
            "config": {"experimental_flag": True, "weight": 0.7},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED


class TestScenarioRoutingValidation:
    """Boundary validation for the multi-model ``routing`` block (issue #17)."""

    def test_valid_weighted_routing_is_accepted(self, staff_client):
        payload = {
            "name": "Routed",
            "slug": "routed",
            "config": {
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "gpt-4o", "weight": 90},
                        {"name": "gpt-4o-mini", "weight": 10},
                    ],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_201_CREATED

    def test_non_object_routing_is_rejected(self, staff_client):
        payload = {
            "name": "Bad Routing",
            "slug": "bad-routing",
            "config": {"routing": "weighted"},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST
        assert "config" in response.json()

    def test_unknown_strategy_is_rejected(self, staff_client):
        payload = {
            "name": "Bad Strategy",
            "slug": "bad-strategy",
            "config": {
                "routing": {
                    "strategy": "round-robin",
                    "providers": [{"name": "gpt-4o"}],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_empty_providers_is_rejected(self, staff_client):
        payload = {
            "name": "No Providers",
            "slug": "no-providers",
            "config": {"routing": {"strategy": "weighted", "providers": []}},
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_provider_without_name_is_rejected(self, staff_client):
        payload = {
            "name": "Nameless",
            "slug": "nameless",
            "config": {
                "routing": {
                    "strategy": "weighted",
                    "providers": [{"weight": 50}],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_too_many_providers_is_rejected(self, staff_client):
        payload = {
            "name": "Too Many",
            "slug": "too-many",
            "config": {
                "routing": {
                    "strategy": "weighted",
                    "providers": [{"name": f"m{i}"} for i in range(21)],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_non_object_provider_entry_is_rejected(self, staff_client):
        payload = {
            "name": "Scalar Provider",
            "slug": "scalar-provider",
            "config": {
                "routing": {"strategy": "weighted", "providers": ["gpt-4o"]},
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_negative_weight_is_rejected(self, staff_client):
        payload = {
            "name": "Negative",
            "slug": "negative",
            "config": {
                "routing": {
                    "strategy": "weighted",
                    "providers": [{"name": "gpt-4o", "weight": -1}],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_boolean_weight_is_rejected(self, staff_client):
        # bool is a subclass of int, so it must be rejected explicitly.
        payload = {
            "name": "Bool Weight",
            "slug": "bool-weight",
            "config": {
                "routing": {
                    "strategy": "weighted",
                    "providers": [{"name": "gpt-4o", "weight": True}],
                },
            },
        }
        response = staff_client.post(LIST_URL, payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_weight_can_be_patched_live(self, staff_client):
        # Acceptance: weights adjust via the API without a redeploy/restart.
        scenario = ScenarioFactory.create(
            slug="tunable-routing",
            config={
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "gpt-4o", "weight": 90},
                        {"name": "gpt-4o-mini", "weight": 10},
                    ],
                },
            },
        )
        new_config = {
            "routing": {
                "strategy": "weighted",
                "providers": [
                    {"name": "gpt-4o", "weight": 50},
                    {"name": "gpt-4o-mini", "weight": 50},
                ],
            },
        }
        response = staff_client.patch(
            _detail_url("tunable-routing"),
            {"config": new_config},
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK
        scenario.refresh_from_db()
        providers = scenario.config["routing"]["providers"]
        assert {p["name"]: p["weight"] for p in providers} == {
            "gpt-4o": 50,
            "gpt-4o-mini": 50,
        }


class TestScenarioDrivesGeneration:
    def test_query_records_referenced_scenario(self, client):
        ScenarioFactory.create(slug="vip", is_active=True)
        response = client.post(
            "/api/conversations/",
            {"message": "hello", "scenario": "vip"},
            format="json",
        )

        assert response.status_code == status.HTTP_201_CREATED
        conversation = Conversation.objects.get(id=response.json()["id"])
        assert conversation.scenario.slug == "vip"
