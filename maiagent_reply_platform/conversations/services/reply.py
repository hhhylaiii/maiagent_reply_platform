from __future__ import annotations

from typing import TYPE_CHECKING

from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role

from .ai_client import get_provider

if TYPE_CHECKING:
    from maiagent_reply_platform.conversations.models import Conversation


def generate_reply(conversation: Conversation) -> Message:
    """Generate and persist an assistant reply for a conversation's latest turn.

    Builds the prompt from the scenario config plus the most recent user message,
    delegates to the scenario's provider, and appends a new assistant ``Message``
    (append-only; never overwrites an existing reply).
    """
    scenario = conversation.scenario
    config = scenario.config or {}
    latest_user_message = conversation.messages.filter(role=Role.USER).latest(
        "created_at",
    )

    system_prompt = config.get("system_prompt", "")
    prompt = f"{system_prompt}\n\n{latest_user_message.content}".strip()

    reply_text = get_provider(scenario).generate(prompt, config)

    return Message.objects.create(
        conversation=conversation,
        role=Role.ASSISTANT,
        content=reply_text,
    )
