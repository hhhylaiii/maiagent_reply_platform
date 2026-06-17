from __future__ import annotations

from uuid import uuid4

from django.conf import settings
from django.db import models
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
    for later multi-model routing (P4). Exactly one active scenario is the
    default, enforced in ``save()``.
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

    def __str__(self) -> str:
        return self.name

    def save(self, *args, **kwargs) -> None:
        """Persist the scenario, enforcing the single-default invariant.

        Setting ``is_default=True`` unsets it on every other scenario so that at
        most one default exists at any time.
        """
        super().save(*args, **kwargs)
        if self.is_default:
            Scenario.objects.exclude(pk=self.pk).filter(is_default=True).update(
                is_default=False,
            )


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
        choices=Status.choices,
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
    role = models.CharField(_("role"), max_length=20, choices=Role.choices)
    content = models.TextField(_("content"))
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["conversation", "created_at"]),
        ]

    def __str__(self) -> str:
        truncated = self.content[:50]
        return f"{self.role}: {truncated}"
