from __future__ import annotations

import random
from collections import Counter
from types import SimpleNamespace

import pytest

from maiagent_reply_platform.conversations.services import ai_client


class TestSimulatedReplyProvider:
    """Unit tests for the provider seam (no DB needed — pure logic)."""

    def test_reply_tags_model_name_and_echoes_prompt(self):
        reply = ai_client.SimulatedReplyProvider().generate(
            "hello world",
            {"model_name": "m1"},
        )
        assert "m1" in reply
        assert "hello world" in reply

    def test_defaults_model_name_when_absent(self):
        reply = ai_client.SimulatedReplyProvider().generate("hi", {})
        assert "simulated-v1" in reply

    def test_explicit_name_overrides_config_model_name(self):
        # A routing-supplied name wins over config["model_name"] so the reply tag
        # reflects the routed provider.
        provider = ai_client.SimulatedReplyProvider(name="gpt-4o")
        reply = provider.generate("hi", {"model_name": "ignored"})
        assert provider.name == "gpt-4o"
        assert "gpt-4o" in reply

    def test_force_failure_raises_ai_service_error(self):
        with pytest.raises(ai_client.AIServiceError):
            ai_client.SimulatedReplyProvider().generate("x", {"force_failure": True})

    def test_force_failure_is_retryable_by_default(self):
        # Transient-looking failures are retried; the existing exhaust-retries
        # path depends on this default staying retryable.
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            ai_client.SimulatedReplyProvider().generate("x", {"force_failure": True})
        assert exc_info.value.retryable is True

    def test_force_failure_non_retryable_raises_non_retryable_error(self):
        # Models a permanent (4xx-style) failure that must fail fast, not retry.
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            ai_client.SimulatedReplyProvider().generate(
                "x",
                {"force_failure_non_retryable": True},
            )
        assert exc_info.value.retryable is False

    def test_simulate_latency_exercises_delay_branch(self):
        # A 1ms cap keeps the test fast while covering the latency path.
        reply = ai_client.SimulatedReplyProvider().generate(
            "ping",
            {"simulate_latency": True, "max_latency_ms": 1},
        )
        assert "ping" in reply


class TestAIServiceError:
    """Retryable classification drives the task's retry-vs-fail-fast decision."""

    def test_defaults_to_retryable(self):
        assert ai_client.AIServiceError("boom").retryable is True

    def test_can_be_marked_non_retryable(self):
        assert (
            ai_client.AIServiceError("bad request", retryable=False).retryable is False
        )


class TestRegistry:
    def test_build_provider_uses_registered_class_with_name(self):
        provider = ai_client.build_provider("simulated-v1")
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
        assert provider.name == "simulated-v1"

    def test_unknown_name_falls_back_to_simulated_tagged_with_name(self):
        # Until real SDKs land, an unknown model name is served by the simulated
        # provider but still tagged with that name for traceability.
        provider = ai_client.build_provider("gpt-4o-mini")
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
        assert provider.name == "gpt-4o-mini"


def _scenario(config: dict) -> SimpleNamespace:
    """A minimal scenario stand-in carrying just ``config`` (no DB needed)."""
    return SimpleNamespace(config=config)


class TestGetProviderNoRouting:
    def test_none_scenario_returns_simulated_provider(self):
        provider = ai_client.get_provider(None)
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
        assert provider.name == "simulated-v1"

    def test_empty_config_returns_simulated_provider(self):
        provider = ai_client.get_provider(_scenario({}))
        assert isinstance(provider, ai_client.SimulatedReplyProvider)

    def test_routing_with_no_providers_returns_simulated_provider(self):
        provider = ai_client.get_provider(_scenario({"routing": {"providers": []}}))
        assert isinstance(provider, ai_client.SimulatedReplyProvider)


class TestGetProviderDefaultStrategy:
    def test_serves_first_declared_provider(self):
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "default",
                    "providers": [
                        {"name": "gpt-4o", "weight": 90},
                        {"name": "gpt-4o-mini", "weight": 10},
                    ],
                },
            },
        )
        provider = ai_client.get_provider(scenario)
        assert provider.name == "gpt-4o"

    def test_absent_strategy_defaults_to_first_provider(self):
        scenario = _scenario(
            {"routing": {"providers": [{"name": "gpt-4o"}]}},
        )
        assert ai_client.get_provider(scenario).name == "gpt-4o"


class TestGetProviderWeightedStrategy:
    def _weighted(self) -> SimpleNamespace:
        return _scenario(
            {
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "gpt-4o", "weight": 90},
                        {"name": "gpt-4o-mini", "weight": 10},
                    ],
                },
            },
        )

    def test_distributes_traffic_by_weight(self):
        # Acceptance: same scenario splits traffic across providers by weight.
        # Seed the RNG for determinism, then assert the ~90/10 split holds.
        sample_size = 2000
        heavy_share_floor = 0.8
        random.seed(1234)
        scenario = self._weighted()
        picks = Counter(
            ai_client.get_provider(scenario).name for _ in range(sample_size)
        )
        assert picks["gpt-4o"] > picks["gpt-4o-mini"]
        # Heavy provider should dominate clearly (well above half).
        assert picks["gpt-4o"] / sample_size > heavy_share_floor

    def test_only_declared_providers_are_chosen(self):
        scenario = self._weighted()
        names = {ai_client.get_provider(scenario).name for _ in range(200)}
        assert names <= {"gpt-4o", "gpt-4o-mini"}

    def test_zero_total_weight_falls_back_to_uniform_choice(self):
        # A misconfigured all-zero routing block must still serve traffic.
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "a", "weight": 0},
                        {"name": "b", "weight": 0},
                    ],
                },
            },
        )
        names = {ai_client.get_provider(scenario).name for _ in range(50)}
        assert names <= {"a", "b"}

    def test_weight_change_takes_effect_without_restart(self):
        # Acceptance: editing weights flips routing immediately (config is read
        # on every call). Flip to 100/0 and confirm the formerly-minor provider
        # never wins.
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "gpt-4o", "weight": 0},
                        {"name": "gpt-4o-mini", "weight": 100},
                    ],
                },
            },
        )
        names = {ai_client.get_provider(scenario).name for _ in range(100)}
        assert names == {"gpt-4o-mini"}


class TestGetProviderFallbackStrategy:
    def _fallback_scenario(self) -> SimpleNamespace:
        return _scenario(
            {
                "routing": {
                    "strategy": "fallback",
                    "providers": [
                        {"name": "primary"},
                        {"name": "secondary"},
                    ],
                },
            },
        )

    def test_uses_primary_when_it_succeeds(self):
        provider = ai_client.get_provider(self._fallback_scenario())
        reply = provider.generate("hi", {})
        assert provider.name == "primary"
        assert "primary" in reply

    def test_falls_back_to_secondary_when_primary_fails(self, monkeypatch):
        # Drive a partial failure: the first candidate raises, the second
        # succeeds. The chain must record the provider that actually replied.
        calls: list[str] = []

        def flaky_build(name: str) -> ai_client.SimulatedReplyProvider:
            calls.append(name)
            provider_obj = ai_client.SimulatedReplyProvider(name=name)
            if name == "boom":

                def _raise(prompt: str, config: dict) -> str:
                    msg = "boom"
                    raise ai_client.AIServiceError(msg)

                provider_obj.generate = _raise  # type: ignore[method-assign]
            return provider_obj

        monkeypatch.setattr(ai_client, "build_provider", flaky_build)

        chain = ai_client.FallbackProvider(["boom", "secondary"])
        reply = chain.generate("hi", {})

        assert chain.name == "secondary"
        assert "secondary" in reply
        assert calls == ["boom", "secondary"]

    def test_raises_when_all_candidates_fail(self):
        provider = ai_client.get_provider(self._fallback_scenario())
        # force_failure makes every simulated candidate raise.
        with pytest.raises(ai_client.AIServiceError):
            provider.generate("hi", {"force_failure": True})

    def test_empty_chain_raises_ai_service_error(self):
        with pytest.raises(ai_client.AIServiceError):
            ai_client.FallbackProvider([]).generate("hi", {})


class TestGetProviderDefensive:
    """Malformed routing config — e.g. saved straight through Admin/shell, which
    bypass the serializer's boundary validation — must degrade to a safe provider
    rather than raising inside the Celery task (which would leave the conversation
    stuck in PROCESSING). Issue #17 finding M1.
    """

    def test_provider_missing_name_degrades_to_simulated(self):
        scenario = _scenario(
            {"routing": {"strategy": "weighted", "providers": [{"weight": 5}]}},
        )
        provider = ai_client.get_provider(scenario)
        assert isinstance(provider, ai_client.SimulatedReplyProvider)

    def test_non_list_providers_degrades_to_simulated(self):
        # e.g. an admin/shell write of `"providers": "gpt-4o"` (a scalar).
        scenario = _scenario(
            {"routing": {"strategy": "weighted", "providers": "gpt-4o"}},
        )
        provider = ai_client.get_provider(scenario)
        assert isinstance(provider, ai_client.SimulatedReplyProvider)

    def test_non_dict_provider_entries_are_skipped(self):
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "default",
                    "providers": ["gpt-4o", {"name": "real"}],
                },
            },
        )
        assert ai_client.get_provider(scenario).name == "real"

    def test_non_integer_weight_does_not_raise(self):
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "weighted",
                    "providers": [
                        {"name": "a", "weight": "lots"},
                        {"name": "b", "weight": "more"},
                    ],
                },
            },
        )
        names = {ai_client.get_provider(scenario).name for _ in range(20)}
        assert names <= {"a", "b"}

    def test_fallback_skips_malformed_entries(self):
        scenario = _scenario(
            {
                "routing": {
                    "strategy": "fallback",
                    "providers": [{"weight": 1}, {"name": "ok"}],
                },
            },
        )
        provider = ai_client.get_provider(scenario)
        reply = provider.generate("hi", {})
        assert provider.name == "ok"
        assert "ok" in reply
