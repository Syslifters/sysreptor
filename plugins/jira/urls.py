from django.urls import include, path
from rest_framework.routers import DefaultRouter, SimpleRouter

from . import views

router = DefaultRouter()
router.trailing_slash = '/?'
router.include_format_suffixes = False

router.register('jira', views.JiraExportViewSet, basename='jira')

configuration_router = SimpleRouter()
configuration_router.trailing_slash = '/?'
configuration_router.register('configuration', views.JiraConfigurationViewSet, basename='jiraconfiguration')


urlpatterns = [
    path('projects/<uuid:project_pk>/', include([
        *router.urls,
    ])),
    *configuration_router.urls,
]
