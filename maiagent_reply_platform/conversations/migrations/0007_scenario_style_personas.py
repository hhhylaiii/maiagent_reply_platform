from __future__ import annotations

from django.db import migrations

# Three canonical scenarios, each with a distinct ``system_prompt`` persona so a
# real model (e.g. local Ollama) produces a recognizably different reply style per
# scenario. The persona is forwarded to Ollama's ``system`` field by
# ``OllamaReplyProvider``.
#
# Each scenario also carries a fixed ``simulated_reply`` returned verbatim by the
# simulated provider, so the three styles stay visible even when no LLM is
# available (``AI_PROVIDER`` falls back to simulated).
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
            "simulated_reply": (
                "嗨，很高興為你服務！我已經收到你的訊息了，這是模擬回覆。"
                "等本機 LLM 啟動後，我會用更貼近你問題的內容回答你。"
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
            "simulated_reply": (
                "您好，感謝您的來信，我們已收到您的問題（此為模擬回覆）。"
                "為協助您處理，請參考以下步驟：\n"
                "1. 確認您遇到的狀況與錯誤訊息。\n"
                "2. 依畫面指示完成操作。\n"
                "3. 若問題仍未解決，我們將盡快為您進一步協助。"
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
            "simulated_reply": (
                "（模擬回覆）重點如下：\n"
                "- 已接收你的請求\n"
                "- 目前為模擬模式，未連接 LLM\n"
                "- 啟動本機模型後將回傳實際結果"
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
    """Reverse only the rows this migration introduced.

    ``default`` predates this migration, so it is left untouched (removing it
    would over-reverse and break the single-default invariant). Note this is an
    asymmetric reverse: ``default``'s config keeps the persona written here rather
    than reverting to migration 0002's text.

    For ``customer-support`` and ``technical``, rows still referenced by a
    ``Conversation`` cannot be deleted (``on_delete=PROTECT``), so they are
    deactivated instead of deleted; unreferenced rows are removed outright.
    """
    scenario = apps.get_model("conversations", "Scenario")
    added = scenario.objects.filter(slug__in=["customer-support", "technical"])
    # Deactivate rows in use so they drop out of the active set without tripping
    # the protected FK; delete the rest so a clean reverse leaves no orphans.
    added.filter(conversations__isnull=False).update(is_active=False)
    added.filter(conversations__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0006_observability_beat_schedule"),
    ]

    operations = [
        migrations.RunPython(seed_style_scenarios, unseed_style_scenarios),
    ]
