from __future__ import annotations

from http import HTTPStatus

import pytest
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator


def test_api_schema_generated_successfully(admin_client):
    """The full drf-spectacular schema endpoint renders for staff."""
    url = reverse("api-schema")
    response = admin_client.get(url)
    assert response.status_code == HTTPStatus.OK


@pytest.mark.django_db
def test_api_schema_not_accessible_by_anonymous_users(client):
    """Schema is gated behind staff permissions (SERVE_PERMISSIONS)."""
    url = reverse("api-schema")
    response = client.get(url)
    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.django_db
def test_schema_builds_without_errors_and_lists_feature_paths():
    """Generating the schema raises nothing and exposes the new endpoints.

    Paths keep the ``/api/`` mount prefix (drf-spectacular does not trim it by
    default). Reconciled against ``specs/001-ai-auto-reply/contracts/openapi.yaml``,
    where the same routes are documented relative to the ``/api`` server URL.
    """
    generator = SchemaGenerator()
    schema = generator.get_schema(request=None, public=True)

    paths = schema["paths"]
    assert "/api/conversations/" in paths
    assert "/api/conversations/{id}/" in paths
    assert "/api/conversations/{id}/messages/" in paths
    assert "/api/scenarios/" in paths
    assert "/api/scenarios/{slug}/" in paths

    # error_detail must never be exposed as a Conversation field (FR-014).
    conversation_props = schema["components"]["schemas"]["Conversation"]["properties"]
    assert "error_detail" not in conversation_props
