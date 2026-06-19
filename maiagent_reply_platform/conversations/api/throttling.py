"""Per-user, tier-aware throttles for the conversation endpoints.

Submit endpoints each enqueue a paid external AI call, so they carry two layers:
a per-minute *burst* cap and a per-hour *sustained* cap. Reads are throttled on a
separate, looser scope. Every rate is resolved per request from
``settings.CONVERSATION_THROTTLES`` keyed by scope then tier, which keeps the
limits env-overridable and ready for paid plans without touching this module.
"""

from __future__ import annotations

from django.conf import settings
from rest_framework.throttling import UserRateThrottle

DEFAULT_TIER = "default"


def get_throttle_tier(user) -> str:
    """Resolve the throttle tier for a user.

    Extension point for tier-based quotas (e.g. paid plans). Today every user is
    on the default tier; exposing a ``throttle_tier`` attribute/property on the
    user model (or a related profile) immediately changes their limits with no
    change here.
    """
    tier = getattr(user, "throttle_tier", None)
    return tier or DEFAULT_TIER


class TieredUserRateThrottle(UserRateThrottle):
    """User-scoped throttle whose rate is chosen by the requester's tier.

    Each scope maps to a ``{tier: rate}`` dict in ``settings.CONVERSATION_THROTTLES``.
    The rate is resolved per request (not at import time), so the same class serves
    every tier and overriding the setting in tests/ops takes effect immediately.
    """

    scope: str  # provided by subclasses

    def __init__(self) -> None:
        # The rate depends on the request's user/tier, so defer resolution to
        # allow_request and skip the parent's eager (static) rate parse.
        self.rate = None
        self.num_requests = None
        self.duration = None

    def allow_request(self, request, view):
        user = getattr(request, "user", None)
        if not (user and user.is_authenticated):
            # Authentication (IsAuthenticated) already rejects anonymous callers;
            # avoid building an unkeyed global bucket for them here.
            return True

        self.rate = self._resolve_rate(get_throttle_tier(user))
        if self.rate is None:
            return True

        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)

    def _resolve_rate(self, tier: str) -> str | None:
        tiers = settings.CONVERSATION_THROTTLES.get(self.scope, {})
        return tiers.get(tier) or tiers.get(DEFAULT_TIER)


class ConversationSubmitBurstThrottle(TieredUserRateThrottle):
    """Short-window cap so a single user cannot spike the queue (per-minute)."""

    scope = "conversation_submit_burst"


class ConversationSubmitSustainedThrottle(TieredUserRateThrottle):
    """Long-window cap on total paid AI calls per user (per-hour)."""

    scope = "conversation_submit_sustained"


class ConversationReadThrottle(TieredUserRateThrottle):
    """Looser cap for polling/list/retrieve, which cost nothing to serve."""

    scope = "conversation_read"
