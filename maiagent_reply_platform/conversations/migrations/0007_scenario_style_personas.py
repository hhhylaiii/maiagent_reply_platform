from __future__ import annotations

from django.db import migrations

# Three canonical scenarios, each with a distinct ``system_prompt`` persona so a
# real model (e.g. local Ollama) produces a recognizably different reply style per
# scenario. The persona is forwarded to Ollama's ``system`` field by
# ``OllamaReplyProvider`` and prefixed onto the echo by the simulated provider.
#
# ``model_name`` stays ``simulated-v1`` so the simulated fallback remains traceable
# when Ollama is unavailable; the active model under Ollama is settings-driven
# (``OLLAMA_MODEL``) and ignores this key.
STYLE_SCENARIOS = [
    {
        "slug": "default",
        "name": "Default",
        "description": (
            "Friendly general assistant — warm, conversational replies. "
            "System default applied when no scenario is specified."
        ),
        "is_default": True,
        "config": {
            "model_name": "simulated-v1",
            "system_prompt": (
                "You are a friendly, approachable assistant for the MaiAgent "
                "Reply Platform. Reply in a warm, conversational tone using "
                "simple everyday language, and stay encouraging and helpful. "
                "Always answer in the same language as the user."
            ),
        },
    },
    {
        "slug": "customer-support",
        "name": "Customer Support Agent",
        "description": (
            "Professional customer support — polite, thorough, step-by-step."
        ),
        "is_default": False,
        "config": {
            "model_name": "simulated-v1",
            "system_prompt": (
                "You are a professional customer support agent. Acknowledge the "
                "customer's issue, reply politely and thoroughly, and give clear "
                "step-by-step guidance. Keep a courteous, formal tone and never "
                "blame the customer. Always answer in the same language as the user."
            ),
        },
    },
    {
        "slug": "technical",
        "name": "Technical Concise",
        "description": (
            "Concise technical assistant — brief, accurate, bullet-pointed."
        ),
        "is_default": False,
        "config": {
            "model_name": "simulated-v1",
            "system_prompt": (
                "You are a concise technical assistant. Reply with brief, "
                "accurate, to-the-point answers and use bullet points where they "
                "improve clarity. Avoid filler and pleasantries. Always answer in "
                "the same language as the user."
            ),
        },
    },
]


def seed_style_scenarios(apps, schema_editor):
    """Create or refresh the three styled scenarios (idempotent).

    ``update_or_create`` keyed on ``slug`` refreshes ``default`` (seeded by
    migration 0002) into the friendly persona and adds ``customer-support`` and
    ``technical``. ``default`` stays the sole ``is_default=True`` row (it already
    is in the DB) and the others are written ``False``, so the partial unique
    ``unique_default_scenario`` constraint holds at every step regardless of order.
    """
    scenario = apps.get_model("conversations", "Scenario")
    for spec in STYLE_SCENARIOS:
        scenario.objects.update_or_create(
            slug=spec["slug"],
            defaults={
                "name": spec["name"],
                "description": spec["description"],
                "config": spec["config"],
                "is_default": spec["is_default"],
                "is_active": True,
            },
        )


def unseed_style_scenarios(apps, schema_editor):
    """Reverse only the scenarios added by this migration.

    ``default`` predates this migration, so removing it would over-reverse and
    break the single-default invariant; only the rows this migration introduced
    (``customer-support`` and ``technical``) are deleted on rollback.
    """
    scenario = apps.get_model("conversations", "Scenario")
    scenario.objects.filter(slug__in=["customer-support", "technical"]).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0006_observability_beat_schedule"),
    ]

    operations = [
        migrations.RunPython(seed_style_scenarios, unseed_style_scenarios),
    ]
