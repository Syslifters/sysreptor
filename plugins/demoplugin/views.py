from rest_framework import permissions, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.settings import api_settings
from sysreptor.plugins.models import NotificationType, UserNotification

from .apps import DemoPluginConfig
from .models import DemoPluginModel
from .serializers import DemoPluginModelSerializer


class DemoPluginModelPermissions(permissions.BasePermission):
    """
    Permission checks for API requests.
    Plugins can define their own user permissions in apps.py and check them via `user.has_permission()`.
    """
    def has_permission(self, request, view):
        if view.action == 'destroy':
            return request.user.has_permission('plugin.demoplugin.delete')
        return True


class DemoPluginModelViewSet(viewsets.ModelViewSet):
    """
    API viewset for DemoPluginModel providing CRUD operations.
    See https://www.django-rest-framework.org/api-guide/viewsets/
    """
    queryset = DemoPluginModel.objects.all()
    serializer_class = DemoPluginModelSerializer
    permission_classes = api_settings.DEFAULT_PERMISSION_CLASSES + [DemoPluginModelPermissions]

    @action(detail=True, methods=['post'])
    def remind(self, request, *args, **kwargs):
        """
        Create an in-app notification for the current user.
        Title, text and link of plugin notifications are passed as additional_content.
        When notifying other users, ensure that they are allowed to access the referenced data.
        """
        instance = self.get_object()
        UserNotification.objects.create_for_users(
            users=[request.user],
            type=NotificationType.PLUGIN,
            additional_content={
                'title': 'Demo Plugin reminder',
                'text': f'Do not forget to take a look at "{instance.name}"',
                'link_url': f'/plugins/{DemoPluginConfig.plugin_id}/demopluginmodels/{instance.id}/',
            },
        )
        return Response(status=204)
