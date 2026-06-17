from __future__ import annotations

from factory import Faker
from factory import LazyFunction
from factory import SubFactory
from factory.django import DjangoModelFactory

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.users.tests.factories import UserFactory


class ScenarioFactory(DjangoModelFactory[Scenario]):
    name = Faker("catch_phrase")
    slug = Faker("slug")
    description = Faker("sentence")
    # LazyFunction returns a fresh dict per instance so factories never share a
    # mutable default (avoids cross-test config pollution).
    config = LazyFunction(
        lambda: {
            "system_prompt": "You are a helpful assistant.",
            "model_name": "simulated-v1",
            "max_latency_ms": 200,
        },
    )
    is_default = False
    is_active = True

    class Meta:
        model = Scenario


class ConversationFactory(DjangoModelFactory[Conversation]):
    user = SubFactory(UserFactory)
    scenario = SubFactory(ScenarioFactory)
    status = Status.PENDING

    class Meta:
        model = Conversation


class MessageFactory(DjangoModelFactory[Message]):
    conversation = SubFactory(ConversationFactory)
    role = Role.USER
    content = Faker("sentence")

    class Meta:
        model = Message
