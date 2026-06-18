from __future__ import annotations

from django.contrib import admin

from .models import Conversation
from .models import Message
from .models import Scenario


class MessageInline(admin.TabularInline):
    """Read-only inline exposing a conversation's full turn history."""

    model = Message
    extra = 0
    can_delete = False
    fields = ("role", "content", "created_at")
    readonly_fields = ("role", "content", "created_at")
    ordering = ("created_at",)

    def has_add_permission(self, request, obj=None) -> bool:
        return False

    def has_change_permission(self, request, obj=None) -> bool:
        # Belt-and-suspenders: fields are already read-only, but deny edits
        # explicitly so the inline stays view-only even if readonly_fields change.
        return False


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    """Staff oversight of conversations and their message history (FR-010)."""

    list_display = ("id", "user", "scenario", "status", "created_at", "updated_at")
    list_filter = ("status", "scenario", "created_at")
    search_fields = ("user__email", "user__name", "messages__content")
    list_select_related = ("user", "scenario")
    # date_hierarchy runs date-aggregation queries on each changelist load. It is
    # fine at the SC-006 target (~10,000 conversations); revisit (or drop) if the
    # table grows to the millions, where the aggregation cost becomes noticeable.
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_per_page = 50
    readonly_fields = ("id", "error_detail", "created_at", "updated_at")
    inlines = (MessageInline,)

    def get_search_results(self, request, queryset, search_term):
        """De-duplicate rows when searching across the messages relation."""
        queryset, may_have_duplicates = super().get_search_results(
            request,
            queryset,
            search_term,
        )
        if may_have_duplicates:
            queryset = queryset.distinct()
        return queryset, may_have_duplicates

    def has_add_permission(self, request) -> bool:
        # Conversations originate from the API, never the admin.
        return False


@admin.register(Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    """Staff management of reply scenarios (FR-011)."""

    list_display = ("name", "slug", "is_default", "is_active", "updated_at")
    list_filter = ("is_default", "is_active")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
    ordering = ("name",)
