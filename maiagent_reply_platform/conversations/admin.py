from __future__ import annotations

from django import forms
from django.contrib import admin
from django.contrib.postgres.search import SearchQuery
from django.contrib.postgres.search import SearchRank
from django.db.models import F
from django.db.models import Max
from django.db.models import Q
from django.db.models import Value
from django.db.models.functions import Coalesce

from .models import Conversation
from .models import Message
from .models import Scenario
from .services.config_validation import ConfigValidationError
from .services.config_validation import validate_routing

# Text search configuration backed by zhparser (see migration 0004). Used for
# both the stored search_vector and the parsed query so Chinese terms segment
# the same way on both sides.
SEARCH_CONFIG = "chinese"
# Forward (user-facing) fields matched with a plain case-insensitive substring;
# message content is matched via the full-text search_vector instead.
USER_SEARCH_FIELDS = ("user__email", "user__name")


class MessageInline(admin.TabularInline):
    """Read-only inline exposing a conversation's full turn history."""

    model = Message
    extra = 0
    can_delete = False
    # ``metadata`` surfaces the routed model per assistant turn (issue #17) so
    # staff can audit which model produced each reply.
    fields = ("role", "content", "metadata", "created_at")
    readonly_fields = ("role", "content", "metadata", "created_at")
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
    # Only declared so the admin renders the search box; the actual matching is
    # done in get_search_results() (message content uses full-text search, not
    # the default ILIKE over these fields).
    search_fields = USER_SEARCH_FIELDS
    list_select_related = ("user", "scenario")
    # date_hierarchy runs date-aggregation queries on each changelist load. It is
    # fine at the SC-006 target (~10,000 conversations); drop it (or move to a
    # pre-aggregated report) as the table approaches the millions. The data-volume
    # exit condition + monitoring is documented in
    # docs/operations/infrastructure.md §9 (issue #20).
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
    list_per_page = 50
    readonly_fields = ("id", "error_detail", "created_at", "updated_at")
    inlines = (MessageInline,)

    @staticmethod
    def _search_query(search_term: str) -> SearchQuery:
        """Parse the term with zhparser so it segments like the stored vector."""
        return SearchQuery(
            search_term,
            config=SEARCH_CONFIG,
            search_type="websearch",
        )

    def get_queryset(self, request):
        """Annotate per-conversation relevance ``rank`` before ordering.

        The ``-rank`` ordering (see get_ordering) is applied while building the
        admin's root queryset, so the annotation must already exist by then.
        ``Max`` over the messages relation introduces a GROUP BY that collapses
        the join to one row per conversation (no ``distinct()`` needed). The
        annotation is only added when searching, so non-search list views are
        unaffected.
        """
        queryset = Conversation.objects.all()
        search_term = request.GET.get("q", "").strip()
        if search_term:
            queryset = queryset.annotate(
                rank=Coalesce(
                    Max(
                        SearchRank(
                            F("messages__search_vector"),
                            self._search_query(search_term),
                        ),
                    ),
                    Value(0.0),
                ),
            )
        ordering = self.get_ordering(request)
        if ordering:
            queryset = queryset.order_by(*ordering)
        return queryset

    def get_search_results(self, request, queryset, search_term):
        """Match user fields (ILIKE) and message content (full-text).

        Message content is matched against the GIN-indexed ``search_vector`` via
        zhparser, so Chinese keywords segment correctly and the query avoids a
        sequential ILIKE scan (issue #16). The ``rank`` used for ordering is
        annotated in get_queryset; here we only apply the WHERE filter.
        """
        search_term = search_term.strip()
        if not search_term:
            return queryset, False

        user_q = Q()
        for field in USER_SEARCH_FIELDS:
            user_q |= Q(**{f"{field}__icontains": search_term})

        queryset = queryset.filter(
            user_q | Q(messages__search_vector=self._search_query(search_term)),
        )
        return queryset, False

    def get_ordering(self, request):
        """Order by relevance when searching, otherwise by the default recency.

        The ``rank`` annotation only exists while a search term is present (see
        get_queryset), so it is only referenced then.
        """
        if request.GET.get("q", "").strip():
            return ["-rank", "-created_at"]
        return super().get_ordering(request)

    def has_add_permission(self, request) -> bool:
        # Conversations originate from the API, never the admin.
        return False


class ScenarioAdminForm(forms.ModelForm):
    """Scenario form that enforces routing boundary validation in the admin.

    Without this, staff editing routing weights through the admin would bypass the
    serializer's checks (the admin writes the JSONField directly), letting a
    malformed routing block reach ``get_provider`` at reply time (issue #17, M1).
    Reuses the shared validator so the admin and API stay in lockstep.
    """

    class Meta:
        model = Scenario
        fields = "__all__"  # noqa: DJ007 - admin builds the field set; keep it model-driven

    def clean_config(self) -> dict:
        config = self.cleaned_data["config"]
        if isinstance(config, dict) and "routing" in config:
            try:
                validate_routing(config["routing"])
            except ConfigValidationError as exc:
                raise forms.ValidationError(str(exc)) from exc
        return config


@admin.register(Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    """Staff management of reply scenarios (FR-011)."""

    form = ScenarioAdminForm
    list_display = ("name", "slug", "is_default", "is_active", "updated_at")
    list_filter = ("is_default", "is_active")
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}
    readonly_fields = ("created_at", "updated_at")
    ordering = ("name",)
