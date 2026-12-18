import io
import json
import os
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import pytest
from django.apps import apps
from django.conf import settings
from django.contrib.staticfiles import finders
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import ProgrammingError
from django.middleware.csp import get_nonce
from django.test import override_settings
from django.urls import reverse
from django.utils.crypto import get_random_string

from sysreptor.api_utils.models import DbConfigurationEntry
from sysreptor.conf.plugins import (
    PluginConfig,
    available_plugins,
    enabled_plugins,
    load_plugins,
    resolve_enabled_plugins,
)
from sysreptor.management.commands import restorebackup
from sysreptor.tests.mock import api_client, create_project, create_user, override_configuration
from sysreptor.users.roles import (
    PREDEFINED_USER_ROLES,
    Permission,
    expand_permissions,
    get_plugin_permissions,
    get_roles_with_permission,
)
from sysreptor.utils.configuration import configuration
from sysreptor.utils.utils import omit_keys

DEMOPLUGIN_ID = 'db365aa0-ed36-4e90-93b6-a28effc4ed47'
DEMOPLUGIN_APPLABEL = 'plugin_db365aa0ed364e9093b6a28effc4ed47'
DEMOPLUGIN_PERMISSION = 'plugin.demoplugin.delete'
DISABLED_PLUGIN_ID = '00000000-0000-0000-0000-000000000000'
CUSTOM_USER_ROLES = [json.dumps({'id': 'plugin_role', 'permissions': ['plugin.*']})]


@contextmanager
def enable_demoplugin():
    # Import config to check if plugin exists
    try:
        from sysreptor_plugins.demoplugin.apps import DemoPluginConfig  # type: ignore
    except ImportError:
        pytest.skip('DemoPlugin not found')

    app_class = DemoPluginConfig.__module__ + '.' + DemoPluginConfig.__name__
    plugin_enabled_in_config = 'demoplugin' in configuration.ENABLED_PLUGINS or DEMOPLUGIN_ID in configuration.ENABLED_PLUGINS
    plugin_installed = app_class in settings.INSTALLED_APPS
    if plugin_enabled_in_config and plugin_installed and _is_demoplugin_migrated():
        yield
        return

    enabled_plugins = list(configuration.ENABLED_PLUGINS)
    if not plugin_enabled_in_config:
        enabled_plugins = enabled_plugins + ['demoplugin']

    installed_apps = settings.INSTALLED_APPS if plugin_installed else settings.INSTALLED_APPS + [app_class]
    with override_settings(
        INSTALLED_APPS=installed_apps,
    ), override_configuration(
        ENABLED_PLUGINS=enabled_plugins,
    ):
        call_command('migrate', app_label=DEMOPLUGIN_APPLABEL, interactive=False)
        yield


def _is_demoplugin_migrated() -> bool:
    from django.db import connection
    from django.db.migrations.recorder import MigrationRecorder

    return MigrationRecorder(connection).migration_qs.filter(app=DEMOPLUGIN_APPLABEL).exists()


@contextmanager
def disable_demoplugin():
    with override_settings(
        INSTALLED_APPS=[app for app in settings.INSTALLED_APPS if app != 'sysreptor_plugins.demoplugin.apps.DemoPluginConfig'],
    ), override_configuration(
        ENABLED_PLUGINS=[p for p in configuration.ENABLED_PLUGINS if p not in ['demoplugin', DEMOPLUGIN_ID]],
    ):
        yield


def create_demopluginmodel(**kwargs):
    from sysreptor_plugins.demoplugin.models import DemoPluginModel  # type: ignore
    return DemoPluginModel.objects.create(**kwargs)


@pytest.mark.django_db()
class TestPluginLoading:
    @enable_demoplugin()
    def test_plugin_loading(self):
        user = create_user(is_superuser=True, admin_permissions_enabled=True)
        client_admin = api_client(user)

        # Test django app of plugin is installed
        assert apps.is_installed('sysreptor_plugins.demoplugin')
        app_config = apps.get_app_config(DEMOPLUGIN_APPLABEL)
        assert app_config is not None

        # Models registered
        model = apps.get_model(DEMOPLUGIN_APPLABEL, 'DemoPluginModel')
        obj = model.objects.create(name='test')
        assert model.objects.filter(pk=obj.pk).exists()

        # Static files
        # Create dummy file when the frontend was not built yet
        from sysreptor_plugins import demoplugin  # noqa: I001
        static_dir = (Path(demoplugin.__path__[0]) / 'static').resolve()
        for name, content in [('plugin.js', ''), ('index.html', '<html><head><script></script></head></html>')]:
            if not (static_dir / name).exists():
                static_dir.mkdir(parents=True, exist_ok=True)
                (static_dir / name).write_text(content)
        finders.get_finder.cache_clear()

        assert api_client().get(f'/static/plugins/{DEMOPLUGIN_ID}/plugin.js').status_code == 200
        res = api_client().get(f'/static/plugins/{DEMOPLUGIN_ID}/index.html', headers={'Sec-Fetch-Dest': 'iframe', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Site': 'same-origin'})
        assert res.status_code == 200
        assert 'Content-Security-Policy' in res.headers
        assert f'<script nonce="{get_nonce(res.wsgi_request)}"' in res.content.decode()
        assert api_client().get(f'/static/plugins/{DEMOPLUGIN_ID}/index.html', headers={'Sec-Fetch-Dest': 'document', 'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Site': 'none'}).status_code == 403

        # URLs registered
        assert api_client().get(reverse(f'{DEMOPLUGIN_APPLABEL}:helloworld')).status_code == 200

        # Plugin frontend_config in api settings
        res = api_client().get(reverse('publicutils-settings'))
        assert res.status_code == 200
        demoplugin_config = next(filter(lambda p: p['id'] == DEMOPLUGIN_ID, res.data['plugins']))
        assert omit_keys(demoplugin_config, ['frontend_entry']) == {'id': DEMOPLUGIN_ID, 'name': 'demoplugin', 'frontend_settings': {
            'setting_value': configuration.PLUGIN_DEMOPLUGIN_SETTING,
        }}

        # Plugin settings regsitered
        configuration.clear_cache()
        assert configuration.PLUGIN_DEMOPLUGIN_SETTING == app_config.configuration_definition['PLUGIN_DEMOPLUGIN_SETTING'].default
        res = client_admin.get(reverse('configuration-definition'))
        assert any(d['id'] == 'PLUGIN_DEMOPLUGIN_SETTING' for d in next(filter(lambda p: p['id'] == DEMOPLUGIN_ID, res.data['plugins']))['fields'])
        assert client_admin.get(reverse('configuration-list')).data['PLUGIN_DEMOPLUGIN_SETTING'] == configuration.PLUGIN_DEMOPLUGIN_SETTING


    def test_load_professional_only(self):
        from sysreptor_plugins.demoplugin.apps import DemoPluginConfig  # type: ignore

        try:
            DemoPluginConfig.professional_only = True
            with mock.patch('sysreptor.conf.plugins.can_load_professional_plugins', return_value=False):
                with override_configuration(ENABLED_PLUGINS=['demoplugin']):
                    assert load_plugins({
                        'PLUGIN_DIRS': settings.PLUGIN_DIRS,
                        'DATABASES': settings.DATABASES,
                        'LOAD_CONFIGURATIONS_FROM_ENV': True,
                        'LOAD_CONFIGURATIONS_FROM_DB': False,
                        'LICENSE': settings.LICENSE,
                    }) == []
        finally:
            DemoPluginConfig.professional_only = False

    @disable_demoplugin()
    def test_load_settings_of_disabled_plugins(self):
        assert not apps.is_installed(DEMOPLUGIN_APPLABEL)
        config = next(filter(lambda p: p.plugin_id == DEMOPLUGIN_ID, available_plugins))
        assert configuration.PLUGIN_DEMOPLUGIN_SETTING == config.configuration_definition['PLUGIN_DEMOPLUGIN_SETTING'].default


@pytest.mark.django_db()
class TestPluginPermissions:
    @pytest.fixture(autouse=True)
    def setUp(self):
        with enable_demoplugin():
            yield

    def test_expand_permissions(self):
        assert DEMOPLUGIN_PERMISSION in get_plugin_permissions()
        assert expand_permissions([DEMOPLUGIN_PERMISSION]) == {DEMOPLUGIN_PERMISSION}
        assert expand_permissions(['plugin.demoplugin.*']) == {DEMOPLUGIN_PERMISSION}
        assert DEMOPLUGIN_PERMISSION in expand_permissions(['plugin.*'])
        assert expand_permissions(['plugin.demoplugin.unknown', 'plugin.unknown.*', 'plugin.demoplugin', 'plugin.demo.*', 'plugin.demoplugin.delete\n']) == set()

    def test_not_granted_by_core_permissions(self):
        assert DEMOPLUGIN_PERMISSION not in expand_permissions([p.value for p in Permission] + ['project.*', 'template.*', 'design.*', 'user.*', 'admin.*'])
        for role in PREDEFINED_USER_ROLES.values():
            assert DEMOPLUGIN_PERMISSION not in role.permissions
        user = create_user(roles=list(PREDEFINED_USER_ROLES.keys()))
        assert not user.has_permission(DEMOPLUGIN_PERMISSION)
        assert DEMOPLUGIN_PERMISSION not in user.effective_permissions

    @pytest.mark.parametrize(('permissions', 'expected'), [
        ([DEMOPLUGIN_PERMISSION], True),
        (['plugin.demoplugin.*'], True),
        (['plugin.*'], True),
        (['plugin.demoplugin.unknown'], False),
        (['plugin.unknown.*'], False),
        (['plugin.demo.*'], False),
    ])
    def test_custom_role(self, permissions, expected):
        with override_configuration(CUSTOM_USER_ROLES=[json.dumps({'id': 'plugin_role', 'permissions': permissions})]):
            # Roles referencing permissions of unknown or disabled plugins stay valid
            assert [json.loads(r)['id'] for r in configuration.CUSTOM_USER_ROLES] == ['plugin_role']

            user = create_user(roles=['plugin_role'])
            assert user.has_permission(DEMOPLUGIN_PERMISSION) == expected
            assert (DEMOPLUGIN_PERMISSION in user.effective_permissions) == expected
            assert ('plugin_role' in get_roles_with_permission(DEMOPLUGIN_PERMISSION)) == expected

            res = api_client(user).get(reverse('publicutils-settings'))
            role = next(r for r in res.data['permissions']['roles'] if r['id'] == 'plugin_role')
            assert role['permissions'] == ([DEMOPLUGIN_PERMISSION] if expected else [])

    @pytest.mark.parametrize('permission', [
        'plugin', 'plugin.', 'plugin.*.delete', 'plugin.demoplugin.Delete', 'plugin.demoplugin.*.*', 'project.plugin.*',
        'plugin.demoplugin.delete\n', 'plugin.*\n',
    ])
    def test_custom_role_invalid_permission(self, permission):
        with override_configuration(CUSTOM_USER_ROLES=[json.dumps({'id': 'plugin_role', 'permissions': [permission]})]):
            assert 'plugin_role' not in [json.loads(r)['id'] for r in configuration.CUSTOM_USER_ROLES]

    def test_admin(self):
        user = create_user(roles=[], is_superuser=True)
        assert not user.has_permission(DEMOPLUGIN_PERMISSION)
        user.admin_permissions_enabled = True
        assert user.has_permission(DEMOPLUGIN_PERMISSION)
        assert DEMOPLUGIN_PERMISSION in user.effective_permissions

    def test_disabled_plugin(self):
        with override_configuration(CUSTOM_USER_ROLES=CUSTOM_USER_ROLES):
            user = create_user(roles=['plugin_role'])
            admin = create_user(roles=[], is_superuser=True, admin_permissions_enabled=True)
            assert user.has_permission(DEMOPLUGIN_PERMISSION)
            with mock.patch('sysreptor.conf.plugins.enabled_plugins', new=[]):
                assert get_plugin_permissions() == set()
                assert not user.has_permission(DEMOPLUGIN_PERMISSION)
                assert user.effective_permissions == []
                assert DEMOPLUGIN_PERMISSION not in admin.effective_permissions

    @override_configuration(CUSTOM_USER_ROLES=CUSTOM_USER_ROLES)
    def test_create_api_token(self):
        def create_token(user, **kwargs):
            client = api_client()
            # Login and re-auth for sensitive operation
            for _ in range(2):
                client.post(reverse('auth-login'), data={'username': user.username, 'password': password})
            return client.post(reverse('apitoken-list', kwargs={'pentestuser_pk': 'self'}), data={'name': 'Test Token'} | kwargs)

        password = get_random_string(32)
        user = create_user(roles=['regular_user', 'plugin_role'], password=password)
        project = create_project(members=[user])

        # Wildcards are expanded
        res = create_token(user, permissions=['plugin.*'])
        assert res.status_code == 201, res.data
        assert res.data['permissions'] == [DEMOPLUGIN_PERMISSION]
        # Unknown permissions
        assert create_token(user, permissions=['plugin.unknown.*']).status_code == 400
        assert create_token(user, permissions=['plugin.demoplugin.unknown']).status_code == 400
        # Plugin permissions are not allowed for project-restricted tokens
        assert create_token(user, permissions=[Permission.PROJECT_READ, DEMOPLUGIN_PERMISSION], projects=[project.id]).status_code == 400

        # Tokens cannot exceed the permissions of the user
        user_without_permission = create_user(roles=['regular_user'], is_superuser=True, password=password)
        assert create_token(user_without_permission, permissions=[DEMOPLUGIN_PERMISSION]).status_code == 400
        assert create_token(user_without_permission, permissions=['plugin.*']).status_code == 400

    @pytest.mark.parametrize(('permission', 'expected'), [
        ('plugin.testplugin.delete', True),
        ('plugin.testplugin.sub_group.delete_all', True),
        ('plugin.testplugin.' + 'a' * 237, True),
        ('plugin.testplugin.' + 'a' * 238, False),
        ('plugin.testplugin.delete\n', False),
        ('plugin.testplugin.Delete', False),
        ('plugin.testplugin.*', False),
        ('plugin.testplugin..delete', False),
        ('plugin.testplugin', False),
        ('plugin.test plugin.delete', False),
        # Permissions of other plugins and core
        ('plugin.demoplugin.delete', False),
        ('plugin.testplugin2.delete', False),
        ('plugin.delete', False),
        ('plugin.*', False),
        ('plugin.', False),
        ('plugin', False),
        ('testplugin.delete', False),
        ('project.read', False),
        (None, False),
        (1, False),
    ])
    def test_permission_definition(self, permission, expected):
        class TestPluginConfig(PluginConfig):
            plugin_id = DISABLED_PLUGIN_ID
            path = settings.BASE_DIR
            permissions = (permission,)

        if expected:
            config = TestPluginConfig('sysreptor_plugins.testplugin', None)
            enabled_plugins.remove(config)
        else:
            with pytest.raises(ImproperlyConfigured, match='invalid permissions'):
                TestPluginConfig('sysreptor_plugins.testplugin', None)
            assert not any(isinstance(p, TestPluginConfig) for p in enabled_plugins)


@pytest.mark.django_db(transaction=True)
class TestPluginBackupRestore:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.client = api_client(create_user(is_system_user=True))
        self.backup_key = 'a' * 30
        with override_settings(BACKUP_KEY=self.backup_key):
            yield

    def create_backup(self):
        res = self.client.post(reverse('utils-backup'), data={'key': self.backup_key})
        assert res.status_code == 200
        return b''.join(res.streaming_content)

    def restore_backup(self, backup):
        call_command(restorebackup.Command(), file=io.BytesIO(backup), keepfiles=True)

    @enable_demoplugin()
    def test_backup_restore_plugin_data(self):
        # Create plugin data
        obj = create_demopluginmodel(name='test')
        # Backup data
        self.restore_backup(self.create_backup())
        # Validate data restored
        obj.refresh_from_db()

    def test_backup_restore_plugin_disabled(self):
        with enable_demoplugin():
            obj = create_demopluginmodel(name='test')
            backup = self.create_backup()

        with disable_demoplugin():
            self.restore_backup(backup)

            with pytest.raises(ProgrammingError, match=f'relation "{DEMOPLUGIN_APPLABEL}_demopluginmodel" does not exist'):
                obj.refresh_from_db()

    def test_backup_restore_new_plugin(self):
        with enable_demoplugin():
            obj = create_demopluginmodel()

        with disable_demoplugin():
            backup = self.create_backup()

        with enable_demoplugin():
            self.restore_backup(backup)

            # Not in backup, because plugin was disabled when the backup was created
            with pytest.raises(obj.DoesNotExist):
                obj.refresh_from_db()
            # Can create new models
            create_demopluginmodel()


@pytest.mark.django_db(transaction=True)
class TestEnabledPluginLoading:
    @pytest.mark.parametrize(('enabled_plugins_db', 'enabled_plugins_env', 'expected'), [
        (['database'], ['env'], ['env']),
        (['database'], None, ['database']),
        (None, ['env'], ['env']),
        (None, [], []),
        (None, None, configuration.definition['ENABLED_PLUGINS'].default),
    ])
    @override_configuration(ENABLED_PLUGINS=[])
    def test_load_enabled_plugins(self, enabled_plugins_db, enabled_plugins_env, expected):
        configuration._force_override.pop('ENABLED_PLUGINS', None)
        DbConfigurationEntry.objects.filter(name='ENABLED_PLUGINS').delete()
        if enabled_plugins_db is not None:
            DbConfigurationEntry.objects.create(name='ENABLED_PLUGINS', value=configuration._encode_json_value(enabled_plugins_db))
        with mock.patch.dict(os.environ, {'ENABLED_PLUGINS': ','.join(enabled_plugins_env or [])}):
            if enabled_plugins_env is None:
                del os.environ['ENABLED_PLUGINS']

            assert resolve_enabled_plugins(databases=settings.DATABASES) == expected
