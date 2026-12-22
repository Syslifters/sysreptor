import logging
from base64 import b64decode
from inspect import cleandoc

from adrf.views import APIView as APIViewAsync
from asgiref.sync import sync_to_async
from channels.layers import channel_layers
from django.conf import settings
from django.utils import timezone
from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework import routers, views, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.serializers import Serializer
from rest_framework.settings import api_settings

from sysreptor.api_utils import backup_utils
from sysreptor.api_utils.healthchecks import run_healthchecks
from sysreptor.api_utils.models import BackupLog
from sysreptor.api_utils.permissions import BackupPermissions, IsAdmin, SpellcheckPermissions
from sysreptor.api_utils.serializers import (
    BackupLogSerializer,
    BackupSerializer,
    CweDefinitionSerializer,
    LanguageToolAddWordSerializer,
    LanguageToolSerializer,
)
from sysreptor.conf import plugins
from sysreptor.pentests.import_export import parse_agent_skills
from sysreptor.pentests.models import Language, ProjectMemberRole, ReviewStatus
from sysreptor.pentests.serializers.common import ImportSerializer
from sysreptor.tasks.models import PeriodicTask
from sysreptor.users.models import AuthIdentity
from sysreptor.users.roles import get_all_roles
from sysreptor.users.serializers import get_oauth
from sysreptor.utils import license
from sysreptor.utils.api import StreamingHttpResponseAsync, ViewSetAsync
from sysreptor.utils.configuration import configuration, reload_server
from sysreptor.utils.fielddefinition.serializers import (
    DynamicObjectSerializer,
    serializer_from_field,
)
from sysreptor.utils.fielddefinition.types import CweField, FieldDefinition, serialize_field_definition
from sysreptor.utils.mail import is_email_configured
from sysreptor.utils.utils import copy_keys, remove_duplicates

log = logging.getLogger(__name__)


class UtilsViewSet(viewsets.GenericViewSet, ViewSetAsync):
    allow_restricted_api_token = True
    pagination_class = None

    def get_serializer_class(self):
        if self.action == 'backup':
            return BackupSerializer
        elif self.action == 'backuplogs':
            return BackupLogSerializer
        elif self.action == 'spellcheck':
            return LanguageToolSerializer
        elif self.action == 'spellcheck_add_word':
            return LanguageToolAddWordSerializer
        else:
            return Serializer

    def get_queryset(self):
        return None

    @extend_schema(exclude=True)
    def list(self, *args, **kwargs):
        return routers.APIRootView(api_root_dict={
            'license': 'utils-license',
            'cwes': 'utils-cwes',
            'spellcheck': 'utils-spellcheck',
            'backup': 'utils-backup',
            'backuplogs': 'utils-backuplogs',
            'settings': 'publicutils-settings',
            'healthcheck': 'publicutils-healthcheck',
            'openapi': 'publicutils-openapi-schema',
            'swagger-ui': 'publicutils-swagger-ui',
        }).get(*args, **kwargs)

    @extend_schema(responses={(200, 'application/octet-stream'): OpenApiTypes.BINARY})
    @action(detail=False, methods=['post'], permission_classes=api_settings.DEFAULT_PERMISSION_CLASSES + [BackupPermissions, license.ProfessionalLicenseRequired])
    def backup(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.data

        if data.get('check'):
            return Response(status=200)

        aes_key = data.get('aes_key')
        if aes_key:
            aes_key = b64decode(aes_key)

        z = backup_utils.create_backup(user=request.user)
        if aes_key:
            z = backup_utils.encrypt_backup(z, aes_key=aes_key)

        if s3_params := data.get('s3_params'):
            backup_utils.upload_to_s3_bucket(z, s3_params)
            return Response(status=200)
        else:
            response = StreamingHttpResponseAsync(backup_utils.to_chunks(z, allow_small_first_chunk=True))
            filename = f'backup-{timezone.now().isoformat()}.zip'
            if aes_key:
                filename += '.crypt'
            else:
                response['Content-Type'] = 'application/zip'

            response['Content-Disposition'] = f"attachment; filename={filename}"
            log.info('Sending Backup')
            return response

    @action(detail=False, methods=['get'], permission_classes=api_settings.DEFAULT_PERMISSION_CLASSES + [BackupPermissions], pagination_class=api_settings.DEFAULT_PAGINATION_CLASS)
    def backuplogs(self, request, *args, **kwargs):
        qs = self.paginate_queryset(BackupLog.objects.all())
        serializer = self.get_serializer(instance=qs, many=True)
        return self.get_paginated_response(serializer.data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_name='license', url_path='license', methods=['get'])
    async def license_info(self, request, *args, **kwargs):
        return Response(data=await license.aget_license_info())

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, methods=['post'], permission_classes=api_settings.DEFAULT_PERMISSION_CLASSES + [license.ProfessionalLicenseRequired, SpellcheckPermissions])
    async def spellcheck(self, request, *args, **kwargs):
        serializer = await self.aget_valid_serializer(data=request.data)
        data = await serializer.spellcheck()
        return Response(data=data)

    @action(detail=False, url_name='spellcheck-add-word', url_path='spellcheck/words', methods=['post'], permission_classes=api_settings.DEFAULT_PERMISSION_CLASSES + [license.ProfessionalLicenseRequired, SpellcheckPermissions])
    async def spellcheck_add_word(self, request, *args, **kwargs):
        serializer = await self.aget_valid_serializer(data=request.data)
        data = await serializer.save()
        return Response(data=data)

    @extend_schema(responses=CweDefinitionSerializer(many=True))
    @action(detail=False, methods=['get'])
    def cwes(self, request, *args, **kwargs):
        return Response(data=CweField.cwe_definitions())


class PublicUtilsViewSet(viewsets.GenericViewSet):
    authentication_classes = []
    permission_classes = []
    allow_restricted_api_token = True

    @extend_schema(exclude=True)
    def list(self, *args, **kwargs):
        return routers.APIRootView(api_root_dict={
            'settings': 'publicutils-settings',
            'healthcheck': 'publicutils-healthcheck',
            'openapi': 'publicutils-openapi-schema',
            'swagger-ui': 'publicutils-swagger-ui',
        }).get(*args, **kwargs)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_name='settings', url_path='settings', authentication_classes=api_settings.DEFAULT_AUTHENTICATION_CLASSES)
    def settings_endpoint(self, request, *args, **kwargs):
        languages = [{
            'code': l.value,
            'name': l.label,
            'spellcheck': l.spellcheck,
            'enabled': not configuration.PREFERRED_LANGUAGES or l.value in configuration.PREFERRED_LANGUAGES,
        } for l in remove_duplicates(list(map(Language, configuration.PREFERRED_LANGUAGES or [])) + list(Language))]

        auth_providers = \
            ([{'type': 'local', 'id': 'local', 'name': 'Local User'}] if configuration.LOCAL_USER_AUTH_ENABLED or not license.is_professional() else []) + \
            ([{'type': AuthIdentity.PROVIDER_REMOTE_USER, 'id': AuthIdentity.PROVIDER_REMOTE_USER, 'name': 'Remote User'}] if configuration.REMOTE_USER_AUTH_ENABLED and license.is_professional() else []) + \
            ([{'type': 'oidc', 'id': k, 'name': v[1].get('label', k)} for k, v in (get_oauth()._registry or {}).items()] if license.is_professional() else [])

        public_settings = {
            'auth_providers': auth_providers,
            'default_auth_provider': configuration.DEFAULT_AUTH_PROVIDER,
            'default_reauth_provider': configuration.DEFAULT_REAUTH_PROVIDER,
            'elastic_apm_rum_config': settings.ELASTIC_APM_RUM_CONFIG if settings.ELASTIC_APM_RUM_ENABLED else None,
            'languages': languages,
            'license': copy_keys(license.check_license(), ['type', 'error']),
            'features': {
                'websockets': not settings.DISABLE_WEBSOCKETS and 'default' in channel_layers,
                'forgot_password': license.is_professional() and configuration.FORGOT_PASSWORD_ENABLED and configuration.LOCAL_USER_AUTH_ENABLED and is_email_configured() and '*' not in settings.ALLOWED_HOSTS,
            },
            'permissions': {},
            'plugins': [
                {
                    'id': p.plugin_id,
                    'name': p.name.split('.')[-1],
                    'frontend_entry': p.get_frontend_entry(request),
                    'frontend_settings': p.get_frontend_settings(request),
                } for p in plugins.enabled_plugins
            ],
        }
        if not request.user.is_authenticated:
            return Response(public_settings)

        from sysreptor.ai.agents.base import get_model_configs
        ai_agent_models = [
            {'id': m.get('id'), 'label': m.get('label', m.get('id'))}
            for m in get_model_configs(include_hidden=False)
        ]
        return Response(public_settings | {
            'statuses': ReviewStatus.get_definitions(),
            'project_member_roles': [{'role': r.role, 'default': r.default} for r in ProjectMemberRole.predefined_roles],
            'archiving_threshold': int(configuration.ARCHIVING_THRESHOLD),
            'ai_agent_disclaimer': configuration.AI_AGENT_DISCLAIMER,
            'ai_agent_models': ai_agent_models,
            'features': public_settings['features'] | {
                'private_designs': configuration.ENABLE_PRIVATE_DESIGNS,
                'spellcheck': bool(settings.SPELLCHECK_URL and license.is_professional()),
                'archiving': license.is_professional(),
                'permissions': license.is_professional(),
                'backup': bool(settings.BACKUP_KEY and license.is_professional()),
                'sharing': not configuration.DISABLE_SHARING,
                'ai_agent': bool(configuration.AI_AGENT_ENABLED),
            },
            'permissions': public_settings['permissions'] | {
                'roles': [{
                    'id': r.id,
                    'name': r.name,
                    'description': r.description,
                    'permissions': sorted(str(p) for p in r.permissions),
                    'is_predefined': r.is_predefined,
                } for r in get_all_roles().values()],
                'default_user_roles': list(configuration.DEFAULT_USER_ROLES or []),
            },
        })


class HealthcheckApiView(APIViewAsync):
    authentication_classes = []
    permission_classes = []

    @extend_schema(responses={200: OpenApiTypes.OBJECT, 503: OpenApiTypes.OBJECT})
    async def get(self, request, *args, **kwargs):
        res = await sync_to_async(run_healthchecks)(settings.HEALTH_CHECKS)

        if res.status_code == 200:
            # Schedule periodic tasks
            try:
                await PeriodicTask.objects.schedule_pending_tasks()
            except Exception:
                logging.exception('Error while scheduling periodic tasks')

        return res


class PluginApiView(views.APIView):
    schema = None

    def get(self, request, *args, **kwargs):
        out = {}
        for p in plugins.enabled_plugins:
            plugin_api_root = None
            if p.urlpatterns:
                plugin_api_root = request.build_absolute_uri(f'/api/plugins/{p.plugin_id}/api/')
            out[p.name.split('.')[-1]] = plugin_api_root
        return Response(data=out)


class PublicAPIRootView(routers.APIRootView):
    authentication_classes = []
    permission_classes = []


class ConfigurationViewSet(viewsets.ViewSet):
    permission_classes = api_settings.DEFAULT_PERMISSION_CLASSES + [IsAdmin]

    def get_serializer(self, **kwargs):
        instance = kwargs.pop('instance', None)
        if not instance:
            instance = {}
            for d in configuration.definition.fields:
                if d.extra_info.get('internal'):
                    continue
                value = configuration.get(d.id)
                if d.extra_info.get('secret') and d.extra_info.get('set_in_env'):
                    if isinstance(value, str):
                        value = '*** REDACTED ***'
                    elif isinstance(value, list) and len(value) > 0 and isinstance(value[0], str):
                        value = ['*** REDACTED ***'] * len(value)
                    else:
                        value = None
                instance[d.id] = value
        return DynamicObjectSerializer(
            fields={f.id: serializer_from_field(f, validate_values=True, read_only=f.extra_info.get('set_in_env', False) or f.extra_info.get('read_only', False)) for f in configuration.definition.fields if not f.extra_info.get('internal')},
            instance=instance,
            **kwargs)

    def list(self, request, *args, **kwargs):
        serializer = self.get_serializer()
        return Response(data=serializer.data)

    def create(self, *args, **kwargs):
        return self.patch(*args, **kwargs)

    def patch(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)

        configuration.update(serializer.validated_data)

        # Reload server to ensure that the new settings are applied
        # TODO: How to signal the other containers to reload settings when multiple server containers are used for load balancing?
        reload_server()

        return self.list(request, *args, **kwargs)

    @extend_schema(request=ImportSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=False, url_path='parse-agent-skills', methods=['post'])
    def parse_agent_skills(self, request, *args, **kwargs):
        serializer = ImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with serializer.validated_data['file'].open('rb') as f:
            return Response(data=parse_agent_skills(f))

    @action(detail=False, methods=['get'])
    def definition(self, request, *args, **kwargs):
        return Response(data={
            'core': self.serialize_settings_definition(settings.CONFIGURATION_DEFINITION_CORE.keys()),
            'plugins': [{
                'id': p.plugin_id,
                'name': p.name.split('.')[-1],
                'description': cleandoc(p.__doc__) if p.__doc__ else None,
                'professional_only': p.professional_only,
                'enabled': any(p.plugin_id == ep.plugin_id for ep in plugins.enabled_plugins),
                'fields': self.serialize_settings_definition((p.configuration_definition or FieldDefinition()).keys()),
            } for p in plugins.available_plugins],
        })

    def serialize_settings_definition(self, fields):
        definition = FieldDefinition(fields=[f for f in configuration.definition.fields if f.id in fields and not f.extra_info.get('internal')])
        return serialize_field_definition(definition, extra_info=['group', 'set_in_env', 'professional_only', 'read_only'])
