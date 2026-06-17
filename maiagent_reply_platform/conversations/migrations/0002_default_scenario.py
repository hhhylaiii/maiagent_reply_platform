from __future__ import annotations

from django.db import migrations

DEFAULT_SLUG = "default"
DEFAULT_CONFIG = {
    "system_prompt": "You are a helpful assistant for MaiAgent Reply Platform.",
    "model_name": "simulated-v1",
    "max_latency_ms": 200,
}


def create_default_scenario(apps, schema_editor):
    """Seed the single system default scenario required by US1 (FR-009)."""
    Scenario = apps.get_model("conversations", "Scenario")
    Scenario.objects.update_or_create(
        slug=DEFAULT_SLUG,
        defaults={
            "name": "Default",
            "description": "System default scenario applied when none is specified.",
            "config": DEFAULT_CONFIG,
            "is_default": True,
            "is_active": True,
        },
    )


def remove_default_scenario(apps, schema_editor):
    """Reverse the seed by removing the default scenario."""
    Scenario = apps.get_model("conversations", "Scenario")
    Scenario.objects.filter(slug=DEFAULT_SLUG).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(create_default_scenario, remove_default_scenario),
    ]
