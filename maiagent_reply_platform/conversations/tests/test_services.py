from __future__ import annotations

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

    def test_force_failure_raises_ai_service_error(self):
        with pytest.raises(ai_client.AIServiceError):
            ai_client.SimulatedReplyProvider().generate("x", {"force_failure": True})

    def test_simulate_latency_exercises_delay_branch(self):
        # A 1ms cap keeps the test fast while covering the latency path.
        reply = ai_client.SimulatedReplyProvider().generate(
            "ping",
            {"simulate_latency": True, "max_latency_ms": 1},
        )
        assert "ping" in reply

    def test_get_provider_returns_simulated_provider(self):
        provider = ai_client.get_provider(None)
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
