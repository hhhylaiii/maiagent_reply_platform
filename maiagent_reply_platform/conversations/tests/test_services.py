from __future__ import annotations

import json
import random
import urllib.error
from collections import Counter
from types import SimpleNamespace
from typing import Self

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

    def test_simulated_reply_returns_fixed_canned_answer(self):
        # When a scenario carries a fixed ``simulated_reply``, the simulated
        # provider returns it verbatim so each scenario shows a distinct, stable
        # style even when no LLM is available.
        canned = "Thanks for reaching out — here is how to reset your password."
        reply = ai_client.SimulatedReplyProvider().generate(
            "anything the user typed",
            {"simulated_reply": canned, "system_prompt": "ignored here"},
        )
        assert reply == canned

    def test_blank_simulated_reply_falls_back_to_echo(self):
        reply = ai_client.SimulatedReplyProvider().generate(
            "hello world",
            {"simulated_reply": "   ", "model_name": "m1"},
        )
        assert "hello world" in reply

    def test_force_failure_wins_over_simulated_reply(self):
        with pytest.raises(ai_client.AIServiceError):
            ai_client.SimulatedReplyProvider().generate(
                "x",
                {"simulated_reply": "canned", "force_failure": True},
            )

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


# ---------------------------------------------------------------------------
# Ollama local LLM provider + env-driven source switching (issue #24)
# ---------------------------------------------------------------------------


class _FakeResponse:
    """Minimal stand-in for an ``http.client.HTTPResponse`` context manager."""

    def __init__(self, body: object, status: int = 200) -> None:
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False


def _patch_urlopen(monkeypatch, handler) -> None:
    """Replace ``urllib.request.urlopen`` used inside the module under test."""
    monkeypatch.setattr(ai_client.urllib.request, "urlopen", handler)


def _raising_urlopen(error: Exception):
    """A ``urlopen`` stand-in that raises ``error`` (built by the caller, so the
    raise uses a variable and stays lint-clean)."""

    def _handler(*_a: object, **_k: object):
        raise error

    return _handler


@pytest.fixture(autouse=True)
def _reset_probe_cache():
    """Keep the module-level probe cache from leaking across tests."""
    ai_client.reset_probe_cache()
    yield
    ai_client.reset_probe_cache()


def _ollama_provider() -> ai_client.OllamaReplyProvider:
    return ai_client.OllamaReplyProvider(
        model="llama3.2",
        base_url="http://localhost:11434",
        timeout=5.0,
    )


class TestOllamaReplyProvider:
    def test_generate_returns_response_text(self, monkeypatch):
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse({"response": "hello from llama"}),
        )
        provider = _ollama_provider()
        assert provider.generate("hi", {}) == "hello from llama"
        assert provider.name == "llama3.2"

    def test_generate_posts_model_prompt_and_timeout(self, monkeypatch):
        captured: dict = {}

        def _handler(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data)
            captured["timeout"] = timeout
            return _FakeResponse({"response": "ok"})

        _patch_urlopen(monkeypatch, _handler)
        expected_timeout = 7.0
        ai_client.OllamaReplyProvider(
            model="llama3.2",
            base_url="http://localhost:11434/",
            timeout=expected_timeout,
        ).generate("hi", {})

        assert captured["url"] == "http://localhost:11434/api/generate"
        assert captured["body"]["model"] == "llama3.2"
        assert captured["body"]["prompt"] == "hi"
        assert captured["body"]["stream"] is False
        assert captured["timeout"] == expected_timeout

    def test_generate_sends_system_prompt_as_system_field(self, monkeypatch):
        # The scenario persona must ride in Ollama's dedicated ``system`` field
        # (which maps to the model's system template) rather than being pasted in
        # front of the prompt, where small local models tend to ignore it.
        captured: dict = {}

        def _handler(req, timeout=None):
            captured["body"] = json.loads(req.data)
            return _FakeResponse({"response": "ok"})

        _patch_urlopen(monkeypatch, _handler)
        _ollama_provider().generate(
            "What are your hours?",
            {"system_prompt": "You are a polite support agent."},
        )

        assert captured["body"]["system"] == "You are a polite support agent."
        # User content is sent verbatim; the persona is carried by ``system``.
        assert captured["body"]["prompt"] == "What are your hours?"

    def test_generate_omits_system_field_when_no_system_prompt(self, monkeypatch):
        captured: dict = {}

        def _handler(req, timeout=None):
            captured["body"] = json.loads(req.data)
            return _FakeResponse({"response": "ok"})

        _patch_urlopen(monkeypatch, _handler)
        _ollama_provider().generate("hi", {})

        assert "system" not in captured["body"]

    def test_http_5xx_is_retryable(self, monkeypatch):
        error = urllib.error.HTTPError("http://x", 503, "busy", None, None)
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is True

    def test_http_429_is_retryable(self, monkeypatch):
        error = urllib.error.HTTPError("http://x", 429, "slow down", None, None)
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is True

    def test_http_4xx_is_non_retryable(self, monkeypatch):
        # A 404 (e.g. model not pulled) is a permanent config error: fail fast.
        error = urllib.error.HTTPError("http://x", 404, "model not found", None, None)
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is False

    def test_connection_error_is_retryable(self, monkeypatch):
        error = urllib.error.URLError("connection refused")
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is True

    def test_timeout_is_retryable(self, monkeypatch):
        error = TimeoutError("timed out")
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is True

    def test_empty_response_is_non_retryable(self, monkeypatch):
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse({"response": ""}),
        )
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is False

    def test_invalid_json_is_non_retryable(self, monkeypatch):
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse(b"not json"),
        )
        with pytest.raises(ai_client.AIServiceError) as exc_info:
            _ollama_provider().generate("hi", {})
        assert exc_info.value.retryable is False


class TestOllamaProbe:
    def test_available_when_configured_model_present(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        settings.OLLAMA_BASE_URL = "http://localhost:11434"
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse(
                {"models": [{"name": "llama3.2:latest"}]},
            ),
        )
        assert ai_client.ollama_available() is True

    def test_unavailable_when_configured_model_absent(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse({"models": [{"name": "qwen:latest"}]}),
        )
        assert ai_client.ollama_available() is False

    def test_unavailable_when_no_models(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        _patch_urlopen(monkeypatch, lambda *_a, **_k: _FakeResponse({"models": []}))
        assert ai_client.ollama_available() is False

    def test_unavailable_on_connection_error(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        error = urllib.error.URLError("refused")
        _patch_urlopen(monkeypatch, _raising_urlopen(error))
        assert ai_client.ollama_available() is False

    def test_unavailable_on_non_200_status(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse(
                {"models": [{"name": "llama3.2:latest"}]},
                status=500,
            ),
        )
        assert ai_client.ollama_available() is False

    def test_available_on_exact_model_match(self, settings, monkeypatch):
        # A bare configured name matches an exact tag with no ``:tag`` suffix.
        settings.OLLAMA_MODEL = "llama3.2"
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse({"models": [{"name": "llama3.2"}]}),
        )
        assert ai_client.ollama_available() is True

    def test_available_with_any_model_when_unconfigured(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = ""
        _patch_urlopen(
            monkeypatch,
            lambda *_a, **_k: _FakeResponse({"models": [{"name": "qwen:latest"}]}),
        )
        assert ai_client.ollama_available() is True

    def test_unavailable_when_models_key_missing(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        _patch_urlopen(monkeypatch, lambda *_a, **_k: _FakeResponse({}))
        assert ai_client.ollama_available() is False

    def test_probe_result_is_cached(self, settings, monkeypatch):
        settings.OLLAMA_MODEL = "llama3.2"
        settings.OLLAMA_PROBE_TTL = 60.0
        calls = {"n": 0}

        def _handler(*_a, **_k):
            calls["n"] += 1
            return _FakeResponse({"models": [{"name": "llama3.2:latest"}]})

        _patch_urlopen(monkeypatch, _handler)
        assert ai_client.ollama_available() is True
        assert ai_client.ollama_available() is True
        assert calls["n"] == 1


class TestGetProviderSource:
    def _routed_scenario(self) -> SimpleNamespace:
        return _scenario(
            {"routing": {"providers": [{"name": "gpt-4o"}]}},
        )

    def test_simulated_mode_uses_existing_routing(self, settings):
        settings.AI_PROVIDER = "simulated"
        provider = ai_client.get_provider(self._routed_scenario())
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
        assert provider.name == "gpt-4o"

    def test_ollama_mode_returns_ollama_provider(self, settings):
        settings.AI_PROVIDER = "ollama"
        settings.OLLAMA_MODEL = "llama3.2"
        provider = ai_client.get_provider(self._routed_scenario())
        assert isinstance(provider, ai_client.OllamaReplyProvider)
        assert provider.name == "llama3.2"

    def test_auto_uses_ollama_when_available(self, settings, monkeypatch):
        settings.AI_PROVIDER = "auto"
        settings.OLLAMA_MODEL = "llama3.2"
        monkeypatch.setattr(ai_client, "ollama_available", lambda: True)
        provider = ai_client.get_provider(self._routed_scenario())
        assert isinstance(provider, ai_client.OllamaReplyProvider)

    def test_auto_falls_back_to_simulated_when_unavailable(self, settings, monkeypatch):
        settings.AI_PROVIDER = "auto"
        monkeypatch.setattr(ai_client, "ollama_available", lambda: False)
        provider = ai_client.get_provider(self._routed_scenario())
        assert isinstance(provider, ai_client.SimulatedReplyProvider)
        assert provider.name == "gpt-4o"
