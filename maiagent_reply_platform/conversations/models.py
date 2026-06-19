from __future__ import annotations

from uuid import uuid4

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db import transaction
from django.utils.translation import gettext_lazy as _


class Status(models.TextChoices):
    """Lifecycle of the latest reply generation for a conversation."""

    PENDING = "pending", _("Pending")
    PROCESSING = "processing", _("Processing")
    COMPLETED = "completed", _("Completed")
    FAILED = "failed", _("Failed")


class Role(models.TextChoices):
    """Author of a message turn."""

    USER = "user", _("User")
    ASSISTANT = "assistant", _("Assistant")


class Scenario(models.Model):
    """A named configuration that drives reply generation.

    Carries generation parameters in ``config`` and acts as the extension point
    for later multi-model routing (P4). At most one scenario is the default,
    enforced in ``save()`` and guaranteed at the database level by a partial
    unique constraint.
    """

    name = models.CharField(_("name"), max_length=100, unique=True)
    slug = models.SlugField(_("slug"), max_length=100, unique=True)
    description = models.TextField(_("description"), blank=True)
    config = models.JSONField(_("config"), default=dict)
    is_default = models.BooleanField(_("is default"), default=False)
    is_active = models.BooleanField(_("is active"), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # Hard guarantee at the DB level: at most one row may have
            # is_default=True. Backs up the application-level unset in save()
            # and rejects any concurrent write that would create a second
            # default (which save()'s row-lock window cannot otherwise cover).
            models.UniqueConstraint(
                fields=["is_default"],
                condition=models.Q(is_default=True),
                name="unique_default_scenario",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:
        """Persist the scenario, enforcing the single-default invariant.

        When ``is_default=True``, any other current default is unset *before*
        this row is written, all within one transaction. Doing the unset first
        keeps the partial unique constraint from tripping on the normal
        single-writer path, while the constraint still rejects a genuinely
        concurrent attempt to create a second default.
        """
        with transaction.atomic():
            if self.is_default:
                Scenario.objects.filter(is_default=True).exclude(pk=self.pk).update(
                    is_default=False,
                )
            super().save(*args, **kwargs)


class Conversation(models.Model):
    """A user session owning a scenario and the status of its latest reply."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conversations",
    )
    scenario = models.ForeignKey(
        Scenario,
        on_delete=models.PROTECT,
        related_name="conversations",
    )
    status = models.CharField(
        _("status"),
        max_length=20,
        choices=Status,
        default=Status.PENDING,
    )
    error_detail = models.TextField(_("error detail"), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["status"]),
        ]

    def __str__(self) -> str:
        return f"{self.user} · {self.scenario} · {self.status}"


class Message(models.Model):
    """A single turn within a conversation."""

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    role = models.CharField(_("role"), max_length=20, choices=Role)
    content = models.TextField(_("content"))
    # Per-message routing/provenance details (issue #17). For assistant turns the
    # reply service records ``{"model_name": ...}`` — the provider actually
    # selected by scenario routing — so every reply is traceable to its model for
    # later A/B and cost analysis. User turns leave this an empty dict.
    metadata = models.JSONField(_("metadata"), default=dict, blank=True)
    # Full-text search vector over ``content`` (issue #16). Populated by a
    # database trigger using the ``chinese`` (zhparser) text search
    # configuration, so it is never written from Python — hence ``editable=False``
    # and ``null=True`` (the trigger fills it on INSERT/UPDATE). See migration
    # 0004 for the extension, configuration, trigger, and backfill.
    search_vector = SearchVectorField(
        _("search vector"),
        null=True,
        editable=False,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["conversation", "created_at"]),
            # GIN index backing full-text search so the admin keyword search
            # avoids a sequential ILIKE scan at the SC-006 data target.
            GinIndex(fields=["search_vector"], name="message_search_vector_gin"),
        ]

    def __str__(self) -> str:
        truncated = self.content[:50]
        return f"{self.role}: {truncated}"
