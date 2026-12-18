from rest_framework import permissions, viewsets
from rest_framework.settings import api_settings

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
