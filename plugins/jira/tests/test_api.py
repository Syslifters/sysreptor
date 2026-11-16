import contextlib
import json
import re
from unittest import mock

import pytest
from django.urls import reverse
from sysreptor.tests.mock import (
    api_client,
    create_project,
    create_user,
    override_configuration,
)

from ..apps import JiraExportPluginConfig

PLUGIN_ID = JiraExportPluginConfig.plugin_id
URL_NAMESPACE = JiraExportPluginConfig.label


@contextlib.contextmanager
def mock_jira_request(project_pages=None):
    project_id = '00cb6224-9a41-48f8-a2c0-991b0fb376ca'
    if project_pages is None:
        project_pages = [{
            'startAt': 0,
            'maxResults': 100,
            'isLast': True,
            'values': [
                {'id': project_id, 'key': 'PROJECT', 'name': 'Test Project'},
            ],
        }]

    async def mock_jira_api(client, endpoint, json=None, params=None, **kwargs):
        if endpoint == '/rest/api/3/project/search':
            start_at = (params or {}).get('startAt', 0)
            for page in project_pages:
                if page.get('startAt', 0) == start_at:
                    return page
            raise Exception(f'Unhandled project search startAt={start_at}')
        elif endpoint == '/rest/api/3/project/PROJECT':
            return {
                'id': project_id,
                'key': 'PROJECT',
                'name': 'Test Project',
                'issueTypes': [
                    {'id': '10001', 'name': 'Bug'},
                    {'id': '10002', 'name': 'Task'},
                ],
            }
        elif endpoint == '/rest/api/3/search/jql':
            return {
                'issues': []
            }
        elif endpoint == '/rest/api/3/issue/bulk':
            return {
                'issues': [{
                    'key': f'PROJECT-{i+1}',
                } for i in range(len(json['issueUpdates']))],
            }
        elif re.match(r'/rest/api/3/issue/[\w-]+/attachments', endpoint):
            return [{'id': '10001', 'filename': 'image.png'}]
        elif re.match(r'/rest/api/3/issue/[\w-]+$', endpoint) and kwargs.get('method') == 'PUT':
            return None
        else:
            raise Exception(f'Unhandled mock endpoint: {endpoint}')

    async def mock_jira_get_media_id(client, attachment_id):
        return '12345678-1234-1234-1234-123456789abc'

    with mock.patch('sysreptor_plugins.jira.views.jira_request', new=mock_jira_api) as m, \
         mock.patch('sysreptor_plugins.jira.views.jira_get_media_id', new=mock_jira_get_media_id):
        yield m


@pytest.mark.django_db
class TestJiraAPI:
    @pytest.mark.parametrize(('project', 'user', 'expected'), [
        ('project', 'admin', True),
        ('project', 'member', True),
        ('project', 'reader', False),
        ('project', 'other', False),
        ('project', 'anonymous', False),
        ('readonly', 'admin', True),
        ('readonly', 'member', True),
        ('readonly', 'reader', False),
    ])
    @override_configuration(CUSTOM_USER_ROLES=[
        json.dumps({'id': 'reader', 'name': 'Reader', 'permissions': ['project.read']}),
    ])
    def test_permissions(self, project, user, expected):
        users = {
            'admin': create_user(is_superuser=True, admin_permissions_enabled=True),
            'member': create_user(),
            'reader': create_user(roles=['reader']),
            'other': create_user(),
            'anonymous': None,
        }
        projects = {
            'project': create_project(members=[users['member'], users['reader']]),
            'readonly': create_project(members=[users['member'], users['reader']], readonly=True),
        }
        user = users[user]
        project = projects[project]

        client = api_client(user)
        with mock_jira_request():
            res1 = client.get(reverse(f'{URL_NAMESPACE}:jira-projects', kwargs={'project_pk': project.id}))
            assert (res1.status_code == 200) == expected

            res2 = client.get(reverse(f'{URL_NAMESPACE}:jira-issuetypes', kwargs={'project_pk': project.id}, query={'jira_project': 'PROJECT'}))
            assert (res2.status_code == 200) == expected

            res3 = client.post(reverse(f'{URL_NAMESPACE}:jira-export', kwargs={'project_pk': project.id}), data={
                'jira_project': 'PROJECT',
                'issue_type': 'Bug',
                'issues': [
                    {
                        'finding': project.findings.first().finding_id,
                        'summary': 'Test Issue',
                        'description': {'type': 'doc', 'version': 1, 'content': []},
                    }
                ],
            })
            assert (res3.status_code == 200) == expected
            if expected:
                assert len(res3.data['created']) == 1
                assert len(res3.data['failed']) == 0 

    def test_projects_pagination(self):
        user = create_user(is_superuser=True, admin_permissions_enabled=True)
        project = create_project(members=[user])
        client = api_client(user)

        project_pages = [
            {
                'startAt': 0,
                'maxResults': 100,
                'isLast': False,
                'values': [
                    {'id': '1', 'key': 'AAA', 'name': 'Project A'},
                    {'id': '2', 'key': 'BBB', 'name': 'Project B'},
                ],
            },
            {
                'startAt': 2,
                'maxResults': 100,
                'isLast': True,
                'values': [
                    {'id': '3', 'key': 'ZZZ', 'name': 'Project Z'},
                ],
            },
        ]

        with mock_jira_request(project_pages=project_pages):
            res = client.get(reverse(f'{URL_NAMESPACE}:jira-projects', kwargs={'project_pk': project.id}))

        assert res.status_code == 200
        assert res.data['projects'] == [
            {'id': '1', 'key': 'AAA', 'name': 'Project A'},
            {'id': '2', 'key': 'BBB', 'name': 'Project B'},
            {'id': '3', 'key': 'ZZZ', 'name': 'Project Z'},
        ]

    @pytest.mark.parametrize('jira_project', ['PROJECT\n', 'PROJECT\r\n', 'PRO\nJECT'])
    def test_jira_project_id_rejects_newline(self, jira_project):
        user = create_user(is_superuser=True, admin_permissions_enabled=True)
        project = create_project(members=[user])
        client = api_client(user)

        with mock_jira_request():
            res = client.get(reverse(
                f'{URL_NAMESPACE}:jira-issuetypes',
                kwargs={'project_pk': project.id},
                query={'jira_project': jira_project},
            ))

        assert res.status_code == 400
