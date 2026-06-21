from __future__ import annotations

from typing import TYPE_CHECKING

from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role

from .ai_client import get_provider

if TYPE_CHECKING:
    from maiagent_reply_platform.conversations.models import Conversation


def generate_reply(conversation: Conversation) -> Message:
    """Generate and persist an assistant reply for a conversation's latest turn.

    Sends the latest user message as the prompt and hands the scenario ``config``
    (which carries the per-scenario ``system_prompt`` persona) to the provider, so
    each provider can apply the scenario style its own way — e.g. Ollama routes the
    persona to the model's dedicated ``system`` field rather than pasting it in
    front of the prompt, where small local models tend to ignore it. Appends a new
    assistant ``Message`` (append-only; never overwrites an existing reply).
    """
    scenario = conversation.scenario
    config = scenario.config or {}
    latest_user_message = conversation.messages.filter(role=Role.USER).latest(
        "created_at",
    )

    prompt = latest_user_message.content

    provider = get_provider(scenario)
    reply_text = provider.generate(prompt, config)
    # Read ``name`` after generate() so fallback routing records the provider that
    # actually produced the reply, not just the first one tried.
    return Message.objects.create(
        conversation=conversation,
        role=Role.ASSISTANT,
        content=reply_text,
        metadata={"model_name": provider.name},
    )
