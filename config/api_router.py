from django.conf import settings
from rest_framework.routers import DefaultRouter
from rest_framework.routers import SimpleRouter

from maiagent_reply_platform.conversations.api.views import ConversationViewSet
from maiagent_reply_platform.conversations.api.views import ScenarioViewSet
from maiagent_reply_platform.users.api.views import UserViewSet

router = DefaultRouter() if settings.DEBUG else SimpleRouter()

router.register("users", UserViewSet)
router.register("conversations", ConversationViewSet, basename="conversation")
router.register("scenarios", ScenarioViewSet, basename="scenario")


app_name = "api"
urlpatterns = router.urls
