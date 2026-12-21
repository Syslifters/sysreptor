"""
Unit tests for plugin functionality.

To run this test, execute the following command:
cd sysreptor/dev
docker compose run --rm -e ENABLED_PLUGINS=demoplugin api pytest --pyargs sysreptor_plugins.demoplugin
"""

import json

import pytest
from django.urls import reverse
from rest_framework.test import APIClient
from sysreptor.tests.mock import (
    api_client,
    create_user,
    override_configuration,
)

from ..apps import DemoPluginConfig
from ..models import DemoPluginModel

PLUGIN_ID = DemoPluginConfig.plugin_id
URL_NAMESPACE = DemoPluginConfig.label


@pytest.mark.django_db()
class TestDemoPluginApi:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.user = create_user()
        self.client = api_client(self.user)
        self.demopluginmodel = DemoPluginModel.objects.create(name='Test')

    def test_retrieve(self):
        res = self.client.get(reverse(URL_NAMESPACE + ':demopluginmodel-detail', kwargs={'pk': self.demopluginmodel.id}))
        assert res.status_code == 200
        assert res.data['id'] == str(self.demopluginmodel.id)
        assert res.data['name'] == self.demopluginmodel.name

    def test_create(self):
        res = self.client.post(reverse(URL_NAMESPACE + ':demopluginmodel-list'), data={'name': 'New'})
        assert res.status_code == 201
        obj = DemoPluginModel.objects.get(id=res.data['id'])
        assert obj.name == 'New'

    def test_update(self):
        res = self.client.patch(reverse(URL_NAMESPACE + ':demopluginmodel-detail', kwargs={'pk': self.demopluginmodel.id}), data={'name': 'Updated'})
        assert res.status_code == 200
        self.demopluginmodel.refresh_from_db()
        assert self.demopluginmodel.name == 'Updated'

    def test_delete_requires_permission(self):
        res = self.client.delete(reverse(URL_NAMESPACE + ':demopluginmodel-detail', kwargs={'pk': self.demopluginmodel.id}))
        assert res.status_code == 403
        assert DemoPluginModel.objects.filter(id=self.demopluginmodel.id).exists()

    @override_configuration(CUSTOM_USER_ROLES=[json.dumps({'id': 'demoplugin_admin', 'permissions': ['plugin.demoplugin.delete']})])
    def test_delete(self):
        # Assign the plugin permission via a custom role
        user = create_user(roles=['regular_user', 'demoplugin_admin'])
        res = api_client(user).delete(reverse(URL_NAMESPACE + ':demopluginmodel-detail', kwargs={'pk': self.demopluginmodel.id}))
        assert res.status_code == 204
        assert not DemoPluginModel.objects.filter(id=self.demopluginmodel.id).exists()

    def test_remind(self):
        res = self.client.post(reverse(URL_NAMESPACE + ':demopluginmodel-remind', kwargs={'pk': self.demopluginmodel.id}))
        assert res.status_code == 204
        notification = self.user.notifications.get()
        assert notification.content['title'] == 'Demo Plugin reminder'
        assert notification.content['link_url'] == f'/plugins/{PLUGIN_ID}/demopluginmodels/{self.demopluginmodel.id}/'

    def test_public_echo(self):
        # Public API endpoints are accessible without authentication
        res = api_client().post(reverse(URL_NAMESPACE + ':public-echo'), data={'message': 'Hello'}, format='json')
        assert res.status_code == 200
        assert res.data == {'message': 'Hello'}
        # Only JSON is accepted
        assert api_client().post(reverse(URL_NAMESPACE + ':public-echo'), data={'message': 'Hello'}, format='multipart').status_code == 415

        # Other API endpoints require authentication
        res = api_client().get(reverse(URL_NAMESPACE + ':demopluginmodel-list'))
        assert res.status_code in [401, 403]

    def test_public_echo_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        url = reverse(URL_NAMESPACE + ':public-echo')
        assert client.post(url, data={'message': 'Hello'}, format='json', headers={'Sec-Fetch-Site': 'same-origin'}).status_code == 200
        assert client.post(url, data={'message': 'Hello'}, format='json', headers={'Sec-Fetch-Site': 'cross-site'}).status_code == 403
        assert client.post(url, data={'message': 'Hello'}, format='json', headers={'Sec-Fetch-Site': 'same-site'}).status_code == 403
