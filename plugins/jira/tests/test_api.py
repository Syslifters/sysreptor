import contextlib
import datetime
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


CREATEMETA_FIELDS = [
    {'fieldId': 'summary', 'name': 'Summary', 'required': True, 'schema': {'type': 'string', 'system': 'summary'}},
    {'fieldId': 'issuetype', 'name': 'Issue Type', 'required': True, 'schema': {'type': 'issuetype', 'system': 'issuetype'}},
    {'fieldId': 'priority', 'name': 'Priority', 'required': False, 'schema': {'type': 'priority', 'system': 'priority'}, 'allowedValues': [
        {'id': '1', 'name': 'Critical Vulnerability'},
        {'id': '2', 'name': 'High Vulnerability'},
        {'id': '3', 'name': 'Medium'},
    ]},
    {'fieldId': 'duedate', 'name': 'Due date', 'required': False, 'schema': {'type': 'date', 'system': 'duedate'}},
    {'fieldId': 'customfield_10015', 'name': 'Start date', 'required': False, 'schema': {'type': 'date', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:datepicker', 'customId': 10015}},
    {'fieldId': 'assignee', 'name': 'Assignee', 'required': False, 'schema': {'type': 'user', 'system': 'assignee'}},
    {'fieldId': 'labels', 'name': 'Labels', 'required': False, 'schema': {'type': 'array', 'items': 'string', 'system': 'labels'}},
    {'fieldId': 'customfield_10001', 'name': 'Team', 'required': False, 'schema': {'type': 'team', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:atlassian-team', 'customId': 10001}},
    {'fieldId': 'customfield_10050', 'name': 'Environment Type', 'required': True, 'schema': {'type': 'option', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:select'}, 'allowedValues': [
        {'id': '100', 'value': 'Production'},
        {'id': '101', 'value': 'Staging'},
    ]},
    {'fieldId': 'customfield_10060', 'name': 'Rich Text', 'required': False, 'schema': {'type': 'string', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:textarea'}},
    {'fieldId': 'customfield_10070', 'name': 'Location', 'required': False, 'schema': {'type': 'option-with-child', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:cascadingselect'}, 'allowedValues': [
        {'id': '200', 'value': 'Baku', 'children': [{'id': '201', 'value': 'DC1'}, {'id': '202', 'value': 'DC2'}]},
    ]},
    {'fieldId': 'customfield_10080', 'name': 'Reviewers', 'required': False, 'schema': {'type': 'array', 'items': 'user', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:multiuserpicker'}},
    {'fieldId': 'customfield_10090', 'name': 'Detected at', 'required': False, 'schema': {'type': 'datetime', 'custom': 'com.atlassian.jira.plugin.system.customfieldtypes:datetime'}},
    {'fieldId': 'customfield_10099', 'name': 'Legacy Field', 'required': True, 'schema': {'type': 'any', 'custom': 'com.example:legacy'}},
]


@contextlib.contextmanager
def mock_jira_request(project_pages=None, bulk_result=None, calls=None):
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
        if calls is not None:
            calls.append({
                'method': kwargs.get('method'),
                'endpoint': endpoint,
                'json': json,
                'files': kwargs.get('files'),
            })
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
        elif re.match(r'/rest/api/3/issue/createmeta/PROJECT/issuetypes/\w+$', endpoint):
            return {'startAt': 0, 'maxResults': 100, 'total': len(CREATEMETA_FIELDS), 'fields': CREATEMETA_FIELDS}
        elif endpoint == '/rest/api/3/myself':
            return {'accountId': 'me', 'displayName': 'Jira User'}
        elif endpoint == '/rest/api/3/priority/search':
            return {'isLast': True, 'values': [{'id': '1', 'name': 'Critical Vulnerability'}, {'id': '3', 'name': 'Medium'}]}
        elif endpoint == '/rest/api/3/user/assignable/search':
            return [
                {'accountId': 'acc-1', 'displayName': 'Alice', 'active': True, 'accountType': 'atlassian'},
                {'accountId': 'app-1', 'displayName': 'Automation', 'active': True, 'accountType': 'app'},
            ]
        elif endpoint == '/rest/api/3/search/jql' and 'cf[10001]' in (json or {}).get('jql', ''):
            return {'issues': [
                {'fields': {'customfield_10001': {'id': 'team-1', 'name': 'Red Team'}}},
                {'fields': {'customfield_10001': {'id': 'team-2', 'name': 'Blue Team'}}},
                {'fields': {'customfield_10001': {'id': 'team-1', 'name': 'Red Team'}}},
            ]}
        elif endpoint == '/rest/api/3/search/jql':
            return {
                'issues': []
            }
        elif endpoint == '/rest/api/3/issue/bulk':
            if bulk_result is not None:
                return bulk_result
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

    def test_bulk_partial_failure_keeps_images_on_the_created_issue(self):
        user = create_user(is_superuser=True, admin_permissions_enabled=True)
        project = create_project(
            members=[user],
            findings_kwargs=[{}, {}, {}],
            images_kwargs=[{'name': 'a.png'}, {'name': 'b.png'}, {'name': 'c.png'}],
        )
        findings = list(project.findings.order_by('created'))
        finding_a, finding_b, finding_c = findings

        def image_for(prefix):
            # Upload may keep the name or append a random suffix: a.png or a-<random>.png
            matches = [img for img in project.images.all() if img.name == f'{prefix}.png' or img.name.startswith(f'{prefix}-')]
            assert len(matches) == 1, [img.name for img in project.images.all()]
            return matches[0]

        images = {prefix: image_for(prefix) for prefix in ('a', 'b', 'c')}

        def description(finding, image):
            return {
                'version': 1,
                'type': 'doc',
                'content': [
                    {'type': 'paragraph', 'content': [{'type': 'text', 'text': f'body-{finding.finding_id}'}]},
                    {'type': 'mediaSingle', 'attrs': {'layout': 'center'}, 'content': [
                        {'type': 'media', 'attrs': {'type': 'external', 'url': f'/images/name/{image.name}'}},
                    ]},
                ],
            }

        # B fails validation. Jira returns A and C only, in request order.
        calls = []
        bulk_result = {
            'issues': [
                {'key': 'PROJECT-1'},
                {'key': 'PROJECT-3'},
            ],
            'errors': [{
                'failedElementNumber': 1,
                'elementErrors': {'errorMessages': ['summary is invalid'], 'errors': {}},
            }],
        }
        client = api_client(user)
        with mock_jira_request(bulk_result=bulk_result, calls=calls), override_configuration(
            JIRA_URL='https://jira.example.com',
            JIRA_USERNAME='user',
            JIRA_API_TOKEN='token',  # noqa: S106
        ):
            res = client.post(reverse(f'{URL_NAMESPACE}:jira-export', kwargs={'project_pk': project.id}), data={
                'jira_project': 'PROJECT',
                'issue_type': 'Bug',
                'issues': [
                    {'finding': finding_a.finding_id, 'summary': 'A', 'description': description(finding_a, images['a'])},
                    {'finding': finding_b.finding_id, 'summary': 'B', 'description': description(finding_b, images['b'])},
                    {'finding': finding_c.finding_id, 'summary': 'C', 'description': description(finding_c, images['c'])},
                ],
            })

        assert res.status_code == 200, res.data
        assert [(str(item['finding']), item['jira_key']) for item in res.data['created']] == [
            (str(finding_a.finding_id), 'PROJECT-1'),
            (str(finding_c.finding_id), 'PROJECT-3'),
        ]
        assert [(str(item['finding']), item['error']) for item in res.data['failed']] == [
            (str(finding_b.finding_id), 'summary is invalid'),
        ]

        uploads = [
            (call['endpoint'], call['files']['file'][0])
            for call in calls
            if str(call['endpoint']).endswith('/attachments')
        ]
        assert uploads == [
            ('/rest/api/3/issue/PROJECT-1/attachments', images['a'].name),
            ('/rest/api/3/issue/PROJECT-3/attachments', images['c'].name),
        ]

        puts = {
            call['endpoint']: call['json']['fields']['description']
            for call in calls
            if call['method'] == 'PUT'
        }
        assert set(puts) == {'/rest/api/3/issue/PROJECT-1', '/rest/api/3/issue/PROJECT-3'}
        assert f'body-{finding_a.finding_id}' in str(puts['/rest/api/3/issue/PROJECT-1'])
        assert f'body-{finding_c.finding_id}' in str(puts['/rest/api/3/issue/PROJECT-3'])
        assert f'body-{finding_b.finding_id}' not in str(puts['/rest/api/3/issue/PROJECT-3'])


CRITICAL_CVSS = 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H'
MEDIUM_CVSS = 'CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:U/C:L/I:L/A:N'  # 5.4
JIRA_CREDENTIALS = {
    'JIRA_URL': 'https://jira.example.com',
    'JIRA_USERNAME': 'user',
    'JIRA_API_TOKEN': 'token',
}
PRIORITY_MAPPING = {
    'JIRA_PRIORITY_CRITICAL': 'Critical Vulnerability',
    'JIRA_PRIORITY_HIGH': 'High Vulnerability',
    'JIRA_PRIORITY_MEDIUM': 'Medium',
    'JIRA_PRIORITY_LOW': '',
    'JIRA_PRIORITY_INFO': '',
}
SLA_DAYS = {'critical': 5, 'high': 10, 'medium': 30, 'low': None, 'info': None}


def empty_description():
    return {'type': 'doc', 'version': 1, 'content': []}


@pytest.mark.django_db
class TestJiraIssueFields:
    @pytest.fixture(autouse=True)
    def setUp(self):
        self.user = create_user(is_superuser=True, admin_permissions_enabled=True)
        self.project = create_project(members=[self.user], findings_kwargs=[
            {'data': {'title': 'Critical finding', 'cvss': CRITICAL_CVSS}},
            {'data': {'title': 'Medium finding', 'cvss': MEDIUM_CVSS}},
            {'data': {'title': 'Info finding', 'cvss': None}},
        ])
        self.findings = {f.data['title']: f for f in self.project.findings.all()}
        self.client = api_client(self.user)

    def url(self, name, **query):
        return reverse(f'{URL_NAMESPACE}:jira-{name}', kwargs={'project_pk': self.project.id}, query=query or None)

    def test_createfields(self):
        with mock_jira_request(), override_configuration(**JIRA_CREDENTIALS):
            res = self.client.get(self.url('createfields', jira_project='PROJECT', issue_type='10001'))
        assert res.status_code == 200, res.data
        fields = {f['key']: f for f in res.data['fields']}
        # Managed and unsupported (rich text) fields are not returned
        assert 'summary' not in fields
        assert 'issuetype' not in fields
        assert 'customfield_10099' not in fields
        assert res.data['unsupported_required'] == [{'key': 'customfield_10099', 'name': 'Legacy Field'}]
        assert fields['customfield_10060']['control'] == 'textarea'
        assert fields['customfield_10070']['control'] == 'cascading'
        assert fields['customfield_10070']['options'] == [
            {'value': '200', 'title': 'Baku'},
            {'value': '200:201', 'title': 'Baku / DC1'},
            {'value': '200:202', 'title': 'Baku / DC2'},
        ]
        assert fields['customfield_10080']['control'] == 'multiuser'
        assert fields['customfield_10090']['control'] == 'datetime'
        assert fields['priority']['auto'] == 'priority'
        assert fields['priority']['options'][0] == {'value': '1', 'title': 'Critical Vulnerability'}
        assert fields['duedate']['auto'] == 'due_date'
        assert fields['customfield_10015']['auto'] == 'start_date'
        assert fields['assignee']['control'] == 'user'
        assert fields['labels']['control'] == 'labels'
        assert fields['customfield_10001']['control'] == 'team'
        assert fields['customfield_10050']['control'] == 'select'
        assert fields['customfield_10050']['required']
        # Automatic fields first
        assert [f['auto'] for f in res.data['fields'][:3]] == ['due_date', 'priority', 'start_date']

    def test_users_and_teams(self):
        with mock_jira_request(), override_configuration(**JIRA_CREDENTIALS):
            res_users = self.client.get(self.url('users', jira_project='PROJECT', field='assignee', query=''))
            res_teams = self.client.get(self.url('teams', jira_project='PROJECT', field='customfield_10001', query='red'))
            res_teams_invalid = self.client.get(self.url('teams', jira_project='PROJECT', field='customfield_1) OR (1=1'))
        assert res_users.status_code == 200
        assert res_users.data['users'] == [{'accountId': 'acc-1', 'displayName': 'Alice'}]
        assert res_teams.status_code == 200
        assert res_teams.data['teams'] == [{'id': 'team-1', 'name': 'Red Team'}]
        assert res_teams_invalid.status_code == 200
        assert res_teams_invalid.data['teams'] == []

    @override_configuration(**JIRA_CREDENTIALS, **PRIORITY_MAPPING, JIRA_SLA_DAYS=SLA_DAYS, JIRA_SLA_DAY_MODE='business_days')
    def test_settings_preview(self):
        with mock_jira_request(), mock.patch('django.utils.timezone.localdate', return_value=datetime.date(2026, 12, 17)):  # Thursday
            res = self.client.get(self.url('settings'))
        assert res.status_code == 200, res.data
        previews = {str(p['finding']): p for p in res.data['findings']}
        critical = previews[str(self.findings['Critical finding'].finding_id)]
        assert critical['severity'] == 'critical'
        assert critical['priority'] == 'Critical Vulnerability'
        assert critical['start_date'] == '2026-12-17'
        assert critical['due_date'] == '2026-12-24'  # 5 business days: Fri, Mon, Tue, Wed, Thu
        info = previews[str(self.findings['Info finding'].finding_id)]
        assert info['severity'] == 'info'
        assert info['priority'] is None
        assert info['due_date'] is None
        assert res.data['selection_mode'] == 'default'
        assert res.data['default_target'] is None

    @override_configuration(**JIRA_CREDENTIALS, JIRA_DEFAULT_PROJECT='PROJECT', JIRA_DEFAULT_ISSUE_TYPE='task', JIRA_SELECTION_MODE='locked')
    def test_settings_default_target(self):
        with mock_jira_request():
            res = self.client.get(self.url('settings'))
        assert res.status_code == 200, res.data
        assert res.data['selection_mode'] == 'locked'
        assert res.data['default_target']['project']['key'] == 'PROJECT'
        assert res.data['default_target']['issue_type'] == {'id': '10002', 'name': 'Task'}

    def export(self, findings, extra_fields=None, issue_type='10001', jira_project='PROJECT', calls=None):
        with mock_jira_request(calls=calls), mock.patch('django.utils.timezone.localdate', return_value=datetime.date(2026, 12, 17)):
            return self.client.post(self.url('export'), data={
                'jira_project': jira_project,
                'issue_type': issue_type,
                'issues': [{'finding': f.finding_id, 'summary': f.data['title'], 'description': empty_description()} for f in findings],
                'extra_fields': extra_fields or {},
            })

    @override_configuration(**JIRA_CREDENTIALS, **PRIORITY_MAPPING, JIRA_SLA_DAYS=SLA_DAYS, JIRA_SLA_DAY_MODE='calendar_days')
    def test_export_sets_automatic_and_extra_fields(self):
        calls = []
        res = self.export(
            findings=list(self.findings.values()),
            extra_fields={
                'assignee': 'acc-1',
                'labels': ['pentest', 'q4'],
                'customfield_10001': 'team-1',
                'customfield_10050': '100',
                'customfield_10060': 'line 1\nline 2',
                'customfield_10070': '200:202',
                'customfield_10080': ['acc-1', 'acc-2'],
                'customfield_10090': '2026-12-17T09:30',
            },
            calls=calls,
        )
        assert res.status_code == 200, res.data
        assert len(res.data['created']) == 3
        bulk = next(c for c in calls if c['endpoint'] == '/rest/api/3/issue/bulk')
        by_summary = {u['fields']['summary']: u['fields'] for u in bulk['json']['issueUpdates']}

        critical = by_summary['Critical finding']
        assert critical['priority'] == {'id': '1'}
        assert critical['customfield_10015'] == '2026-12-17'
        assert critical['duedate'] == '2026-12-22'  # 5 calendar days
        assert critical['assignee'] == {'accountId': 'acc-1'}
        assert critical['customfield_10001'] == 'team-1'
        assert critical['customfield_10050'] == {'id': '100'}
        assert critical['labels'] == [f'sysreptor:finding:{self.findings["Critical finding"].finding_id}', 'pentest', 'q4']
        assert critical['project'] == {'id': 'PROJECT'}
        assert critical['customfield_10060'] == {'type': 'doc', 'version': 1, 'content': [
            {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'line 1'}]},
            {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'line 2'}]},
        ]}
        assert critical['customfield_10070'] == {'id': '200', 'child': {'id': '202'}}
        assert critical['customfield_10080'] == [{'accountId': 'acc-1'}, {'accountId': 'acc-2'}]
        assert re.fullmatch(r'2026-12-17T09:30:00\.000[+-]\d{4}', critical['customfield_10090'])

        medium = by_summary['Medium finding']
        assert medium['priority'] == {'id': '3'}
        assert medium['duedate'] == '2027-01-16'

        info = by_summary['Info finding']
        assert 'priority' not in info
        assert 'duedate' not in info
        assert info['customfield_10015'] == '2026-12-17'

    @override_configuration(**JIRA_CREDENTIALS, **PRIORITY_MAPPING, JIRA_SLA_DAYS=SLA_DAYS)
    def test_export_manual_values_override_automatic_values(self):
        calls = []
        res = self.export(
            findings=[self.findings['Critical finding']],
            extra_fields={'priority': '3', 'duedate': '2027-03-01', 'customfield_10015': '2027-01-01'},
            calls=calls,
        )
        assert res.status_code == 200, res.data
        fields = next(c for c in calls if c['endpoint'] == '/rest/api/3/issue/bulk')['json']['issueUpdates'][0]['fields']
        assert fields['priority'] == {'id': '3'}
        assert fields['duedate'] == '2027-03-01'
        assert fields['customfield_10015'] == '2027-01-01'

    @pytest.mark.parametrize('extra_fields', [
        {'customfield_99999': 'x'},  # not on create screen
        {'customfield_10099': 'x'},  # unsupported field type
        {'customfield_10070': '200:999'},  # invalid cascading option
        {'customfield_10050': '999'},  # invalid option
        {'labels': ['with space']},
        {'duedate': 'not-a-date'},
    ])
    @override_configuration(**JIRA_CREDENTIALS)
    def test_export_invalid_extra_fields(self, extra_fields):
        calls = []
        res = self.export(findings=[self.findings['Critical finding']], extra_fields=extra_fields, calls=calls)
        assert res.status_code == 400
        assert not any(c['endpoint'] == '/rest/api/3/issue/bulk' for c in calls)

    @override_configuration(**JIRA_CREDENTIALS, JIRA_DEFAULT_PROJECT='PROJECT', JIRA_DEFAULT_ISSUE_TYPE='Task', JIRA_SELECTION_MODE='locked')
    def test_export_locked_mode(self):
        res_wrong_type = self.export(findings=[self.findings['Critical finding']], issue_type='10001')
        assert res_wrong_type.status_code == 400
        res_wrong_project = self.export(findings=[self.findings['Critical finding']], issue_type='10002', jira_project='OTHER')
        assert res_wrong_project.status_code == 400
        res_ok = self.export(findings=[self.findings['Critical finding']], issue_type='10002', jira_project='PROJECT')
        assert res_ok.status_code == 200, res_ok.data
        assert len(res_ok.data['created']) == 1


@pytest.mark.django_db
class TestJiraConfigurationHelper:
    def url(self, name):
        return reverse(f'{URL_NAMESPACE}:jiraconfiguration-{name}')

    def values(self, **kwargs):
        return {'JIRA_URL': 'https://jira.example.com', 'JIRA_USERNAME': 'user', 'JIRA_API_TOKEN': 'token'} | kwargs

    @pytest.mark.parametrize(('user_kwargs', 'expected'), [
        ({'is_superuser': True, 'admin_permissions_enabled': True}, True),
        ({'is_superuser': True, 'admin_permissions_enabled': False}, False),
        ({}, False),
    ])
    def test_permissions(self, user_kwargs, expected):
        client = api_client(create_user(**user_kwargs))
        with mock_jira_request():
            res1 = client.post(self.url('test'), data={'values': self.values()}, format='json')
            res2 = client.post(self.url('choices'), data={'field': 'JIRA_DEFAULT_PROJECT', 'values': self.values()}, format='json')
        assert (res1.status_code == 200) == expected
        assert (res2.status_code == 200) == expected

    def test_connection(self):
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        with mock_jira_request():
            res = client.post(self.url('test'), data={'values': self.values()}, format='json')
        assert res.status_code == 200
        assert res.data == {'success': True, 'message': 'Connected as Jira User (1 projects)'}

    def test_connection_failure(self):
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        with override_configuration(JIRA_URL='', JIRA_USERNAME='', JIRA_API_TOKEN=''):
            res = client.post(self.url('test'), data={'values': {}}, format='json')
        assert res.status_code == 200
        assert not res.data['success']
        assert 'not properly configured' in res.data['message']

    def test_unsaved_values_are_used(self):
        from sysreptor_plugins.jira.views import jira_credentials_override
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        seen = []
        with mock_jira_request() as mock_api, override_configuration(**JIRA_CREDENTIALS):
            async def capture(*args, **kwargs):
                seen.append(dict(jira_credentials_override.get() or {}))
                return await mock_api(*args, **kwargs)

            with mock.patch('sysreptor_plugins.jira.views.jira_request', new=capture):
                res = client.post(self.url('test'), data={'values': self.values(JIRA_URL='https://other.example.com', JIRA_USERNAME='u2', JIRA_API_TOKEN='t2')}, format='json')
        assert res.data['success']
        assert seen[0] == {'url': 'https://other.example.com', 'username': 'u2', 'api_token': 't2'}
        assert jira_credentials_override.get() is None

    @pytest.mark.parametrize('token', ['', '*** REDACTED ***'])
    def test_stored_token_not_sent_to_other_url(self, token):
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        calls = []
        with mock_jira_request(calls=calls), override_configuration(**JIRA_CREDENTIALS):
            res = client.post(self.url('test'), data={'values': self.values(JIRA_URL='https://attacker.example.com', JIRA_API_TOKEN=token)}, format='json')
            assert res.status_code == 400
            assert calls == []
            # Same URL: the stored token may be used
            res = client.post(self.url('test'), data={'values': self.values(JIRA_URL='https://jira.example.com/', JIRA_API_TOKEN=token)}, format='json')
            assert res.status_code == 200
            assert res.data['success']

    @pytest.mark.parametrize(('field', 'values', 'expected'), [
        ('JIRA_DEFAULT_PROJECT', {}, [{'value': 'PROJECT', 'title': 'Test Project (PROJECT)'}]),
        ('JIRA_DEFAULT_ISSUE_TYPE', {}, []),
        ('JIRA_DEFAULT_ISSUE_TYPE', {'JIRA_DEFAULT_PROJECT': 'PROJECT'}, [{'value': 'Bug', 'title': 'Bug'}, {'value': 'Task', 'title': 'Task'}]),
        ('JIRA_PRIORITY_CRITICAL', {'JIRA_DEFAULT_PROJECT': 'PROJECT', 'JIRA_DEFAULT_ISSUE_TYPE': 'bug'}, [
            {'value': 'Critical Vulnerability', 'title': 'Critical Vulnerability'},
            {'value': 'High Vulnerability', 'title': 'High Vulnerability'},
            {'value': 'Medium', 'title': 'Medium'},
        ]),
        # Without project/issue type: all priorities of the instance
        ('JIRA_PRIORITY_INFO', {}, [{'value': 'Critical Vulnerability', 'title': 'Critical Vulnerability'}, {'value': 'Medium', 'title': 'Medium'}]),
        ('JIRA_START_DATE_FIELD', {'JIRA_DEFAULT_PROJECT': 'PROJECT', 'JIRA_DEFAULT_ISSUE_TYPE': 'Bug'}, [
            {'value': '', 'title': 'Auto-detect (Start date)'},
            {'value': 'customfield_10015', 'title': 'Start date (customfield_10015)'},
        ]),
    ])
    def test_choices(self, field, values, expected):
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        with mock_jira_request():
            res = client.post(self.url('choices'), data={'field': field, 'values': self.values(**values)}, format='json')
        assert res.status_code == 200, res.data
        assert res.data['choices'] == expected

    def test_choices_invalid_field(self):
        client = api_client(create_user(is_superuser=True, admin_permissions_enabled=True))
        res = client.post(self.url('choices'), data={'field': 'JIRA_API_TOKEN', 'values': {}}, format='json')
        assert res.status_code == 400
