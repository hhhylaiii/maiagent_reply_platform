from __future__ import annotations

from django.db import migrations
from django.db import models


class Migration(migrations.Migration):
    dependencies = [
        ("conversations", "0002_default_scenario"),
    ]

    operations = [
        migrations.AddConstraint(
            model_name="scenario",
            constraint=models.UniqueConstraint(
                fields=("is_default",),
                condition=models.Q(is_default=True),
                name="unique_default_scenario",
            ),
        ),
    ]
