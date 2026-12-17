import base64
import contextvars
import itertools
import logging

import httpx
from asgiref.sync import sync_to_async
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.settings import api_settings
from sysreptor.api_utils.permissions import IsAdmin
from sysreptor.pentests.models import PentestProject
from sysreptor.pentests.models.common import get_risk_score_from_data
from sysreptor.pentests.permissions import (
    ProjectPermissions,
    ProjectSubresourcePermissions,
)
from sysreptor.pentests.views import ProjectSubresourceMixin
from sysreptor.plugins import configuration
from sysreptor.utils.api import ViewSetAsync
from sysreptor.utils.crypto import CryptoError

from .adfmedia import (
    SYSREPTOR_IMAGE_PREFIX,
    extract_media_id,
    get_image_size,
    get_referenced_image_names,
    image_name_from_url,
    replace_image_placeholders,
    strip_image_placeholders,
)
from .fields import (
    AutoValue,
    get_unsupported_required_fields,
    parse_create_fields,
    resolve_priority_id,
    to_jira_value,
)
from .serializers import (
    JiraConfigurationChoicesSerializer,
    JiraConfigurationTestSerializer,
    JiraCreateFieldsResponseSerializer,
    JiraExportSerializer,
    JiraIssueTypesResponseSerializer,
    JiraProjectsResponseSerializer,
    JiraSettingsResponseSerializer,
    quote_jql_string,
    validate_jira_project_id_or_key,
)
from .sla import SEVERITY_LEVELS, SlaDayMode, add_sla_days, get_sla_days, normalize_severity

# Credentials used instead of the stored configuration (for testing unsaved settings on the settings page)
jira_credentials_override: contextvars.ContextVar[dict | None] = contextvars.ContextVar('jira_credentials_override', default=None)
REDACTED = '*** REDACTED ***'


def format_jira_errors(data: dict | None) -> str | None:
    """
    Extract messages from a Jira ErrorCollection or bulk error response.
    """
    if not isinstance(data, dict):
        return None
    msgs = []
    if data.get('errorMessages'):
        msgs = [str(m) for m in data.get('errorMessages') if m]
    elif data.get('errors'):
        errors = data.get('errors')
        if isinstance(errors, dict):
            msgs = [str(v) for v in errors.values() if v]
        elif isinstance(errors, list):
            msgs = list(dict.fromkeys(
                m for err in errors
                if (m := format_jira_errors(err.get('elementErrors')))
            ))
    return ', '.join(msgs) or None


def format_validation_error(e: ValidationError) -> str:
    detail = e.detail
    if isinstance(detail, list) and detail:
        return str(detail[0])
    return str(detail)


async def get_jira_config() -> tuple[str, dict]:
    override = jira_credentials_override.get() or {}
    base_url = (override.get('url') or await configuration.aget('JIRA_URL') or '').rstrip('/')
    username = override.get('username') or await configuration.aget('JIRA_USERNAME')
    api_token = override.get('api_token') or await configuration.aget('JIRA_API_TOKEN')

    if not all([base_url, username, api_token]):
        raise ValidationError(
            'Jira plugin is not properly configured. '
            'Please configure JIRA_URL, JIRA_USERNAME, and JIRA_API_TOKEN in plugin settings.'
        )
    return base_url, {
        'Authorization': f"Basic {base64.b64encode(f"{username}:{api_token}".encode()).decode()}",
    }


async def jira_request(client: httpx.AsyncClient, method: str, endpoint: str, **kwargs) -> dict:
    base_url, auth_headers = await get_jira_config()

    try:
        response = await client.request(
            method=method, 
            url=f"{base_url}{endpoint}", 
            headers={
                **auth_headers,
                **kwargs.pop('headers', {}),
            }, 
            timeout=kwargs.pop('timeout', httpx.Timeout(60.0, connect=10.0)),
            **kwargs,
        )
        response.raise_for_status()
        return None if response.status_code in [204] else response.json()
    except httpx.TimeoutException as e:
        raise ValidationError(
            'Jira API request timed out. The Jira server took too long to respond. '
            'Try exporting fewer issues at once, or check that the Jira server is reachable and responsive.'
        ) from e
    except httpx.HTTPStatusError as e:
        try:
            body = e.response.json()
        except ValueError:
            body = None
        raise ValidationError(format_jira_errors(body) or f'Jira API request failed: {e}') from e
    except httpx.HTTPError as e:
        logging.exception(f'Jira API request failed: {e}')
        raise ValidationError(f'Jira API request failed: {e}') from e


async def jira_get_media_id(client: httpx.AsyncClient, attachment_id: str) -> str | None:
    """
    Resolve the Media Services file ID of a Jira attachment.
    Jira has no public API for this. GET /attachment/content/{id} redirects to
    https://api.media.atlassian.com/file/<media-id>/binary?... and the ID is taken from that URL.
    """
    base_url, auth_headers = await get_jira_config()
    try:
        response = await client.get(
            f"{base_url}/rest/api/3/attachment/content/{attachment_id}",
            headers=auth_headers,
            follow_redirects=False,
        )
    except httpx.HTTPError:
        return None
    if not response.is_redirect:
        return None
    return extract_media_id(response.headers.get('location'))


def read_image_data(image) -> bytes | None:
    try:
        with image.file.open('rb') as f:
            return f.read()
    except (OSError, ValueError, CryptoError):
        return None


async def upload_attachment(client: httpx.AsyncClient, jira_key: str, name: str, data: bytes) -> str | None:
    """Upload an image as attachment. Returns the attachment ID."""
    try:
        result = await jira_request(
            client,
            method='POST',
            endpoint=f"/rest/api/3/issue/{jira_key}/attachments",
            headers={
                'X-Atlassian-Token': 'no-check',
                'Accept': 'application/json',
            },
            files={
                'file': (name, data, 'application/octet-stream'),
            },
        )
    except ValidationError:
        return None
    if isinstance(result, list) and result and result[0].get('id'):
        return str(result[0]['id'])
    return None


async def embed_images(client: httpx.AsyncClient, jira_key: str, description: dict, images_by_name: dict, existing_attachments: dict | None = None) -> dict:
    """
    Upload images referenced in the description (unless already attached to the issue)
    and replace the image placeholders with inline media nodes.
    """
    image_names = get_referenced_image_names(description)
    if not image_names:
        return description

    jira_base_url, _ = await get_jira_config()
    existing_attachments = existing_attachments or {}
    media_attrs_by_name = {}
    for name in image_names:
        image = images_by_name.get(name)
        data = read_image_data(image) if image else None
        attachment_id = existing_attachments.get(name)
        if not attachment_id and data is not None:
            attachment_id = await upload_attachment(client, jira_key, name, data)
        if not attachment_id:
            continue

        if media_id := await jira_get_media_id(client, attachment_id):
            # Same node structure the Jira editor creates for pasted images
            attrs = {'type': 'file', 'id': media_id, 'collection': ''}
        else:
            # Fallback: reference the attachment by URL (rendered with the user's Jira session)
            attrs = {'type': 'external', 'url': f"{jira_base_url}/rest/api/3/attachment/content/{attachment_id}"}
        # Without width/height the Jira renderer falls back to a small default size (250x200)
        if size := get_image_size(data):
            attrs['width'], attrs['height'] = size
        media_attrs_by_name[name] = attrs
    return replace_image_placeholders(description, media_attrs_by_name)


def get_existing_attachments(jira_issue: dict) -> dict[str, str]:
    """Map filename -> attachment ID (latest upload wins for duplicate filenames)."""
    attachments = sorted(
        jira_issue.get('fields', {}).get('attachment') or [],
        key=lambda a: int(a['id']) if str(a.get('id', '')).isdigit() else 0,
    )
    return {a['filename']: str(a['id']) for a in attachments if a.get('filename') and a.get('id')}


async def fetch_jira_projects(client: httpx.AsyncClient) -> list[dict]:
    """Fetch all Jira projects visible to the configured user, following pagination."""
    projects = []
    start_at = 0

    while True:
        data = await jira_request(
            client,
            method='GET',
            endpoint='/rest/api/3/project/search',
            params={
                'startAt': start_at,
                'maxResults': 100,
            },
        )
        values = data.get('values') or []
        projects.extend([
            {'id': p['id'], 'key': p['key'], 'name': p['name']}
            for p in values
        ])

        if data.get('isLast', True) or not values:
            break

        start_at = data.get('startAt', start_at) + len(values)

    return projects


async def search_existing_issues(client: httpx.AsyncClient, jira_project: str, issues: list) -> tuple[list, list]:
    """
    Search for existing Jira issues by finding labels.
    
    Returns:
        Tuple of (existing_issues, new_issues)
        - existing_issues: Dictionary mapping finding_id to issue data (key, summary, description)
        - new_issues: List of issues that don't exist in Jira yet
    """
    if not issues:
        return {}, []
    
    existing_issues = {}
    issue_infos_by_label = {f"sysreptor:finding:{issue['finding'].finding_id}": issue for issue in issues}
    
    try:
        # Search for all issues with any of these labels in the target project
        label_conditions = ' OR '.join([f'labels = {quote_jql_string(label)}' for label in issue_infos_by_label.keys()])
        search_result = await jira_request(
            client,
            method='POST',
            endpoint='/rest/api/3/search/jql',
            json={
                'jql': f'project = {quote_jql_string(jira_project)} AND ({label_conditions})',
                'fields': ['id', 'key', 'labels', 'summary', 'description', 'attachment'],
                'maxResults': 1000,
            }
        )
        # Map each finding ID to its corresponding Jira issue data
        for jira_issue in search_result.get('issues', []):
            issue_info = next(filter(None, (issue_infos_by_label.get(lbl) for lbl in jira_issue.get('fields', {}).get('labels', []))), None)
            if issue_info and issue_info['finding'].finding_id not in existing_issues:
                issue_info['jira_issue'] = jira_issue
                existing_issues[issue_info['finding'].finding_id] = issue_info
    except ValidationError:
        # If search fails, return empty dict (all issues will be created)
        pass
    
    new_issues = [issue for issue in issues if issue['finding'].finding_id not in existing_issues]
    existing_issues = list(existing_issues.values())
    return existing_issues, new_issues


async def update_jira_issues(client: httpx.AsyncClient, existing_issues: list, images_by_name: dict) -> tuple[list, list, list]:
    """
    Update existing Jira issues that have changed.
    
    Returns:
        Tuple of (updated_issues, unchanged_issues, failed_issues)
    """
    jira_base_url = (await configuration.aget('JIRA_URL') or '').rstrip('/')

    updated_issues = []
    unchanged_issues = []
    failed_issues = []
    
    for existing_issue in existing_issues:
        jira_issue = existing_issue['jira_issue']
        jira_fields = jira_issue.get('fields', {})
        jira_key = jira_issue['key']

        # Upload new images and embed them inline (already attached images are reused)
        description = await embed_images(
            client, jira_key, existing_issue['description'], images_by_name,
            existing_attachments=get_existing_attachments(jira_issue),
        )
        
        # Check if summary or description has changed
        if (jira_fields.get('summary', '') != existing_issue['summary'] or 
            jira_fields.get('description', {}) != description):
            # Issue needs updating
            try:
                await jira_request(
                    client,
                    method='PUT',
                    endpoint=f'/rest/api/3/issue/{jira_key}',
                    json={
                        'fields': {
                            'summary': existing_issue['summary'],
                            'description': description,
                        }
                    }
                )
                updated_issues.append({
                    'finding': existing_issue['finding'].finding_id,
                    'jira_key': jira_key,
                    'jira_url': f"{jira_base_url}/browse/{jira_key}",
                })
            except ValidationError as e:
                failed_issues.append({
                    'finding': existing_issue['finding'].finding_id,
                    'error': format_validation_error(e),
                })
        else:
            # Issue is already up to date
            unchanged_issues.append({
                'finding': existing_issue['finding'].finding_id,
                'jira_key': jira_key,
                'jira_url': f"{jira_base_url}/browse/{jira_key}",
            })
    
    return updated_issues, unchanged_issues, failed_issues


async def create_jira_issues(client: httpx.AsyncClient, issues_to_create: list, jira_project: str, issue_type: str, images_by_name: dict, extra_fields_by_finding: dict | None = None) -> tuple[list, list]:
    """
    Create new Jira issues in batches, upload images as attachments and embed them inline.
    
    Returns:
        Tuple of (created_issues, failed_issues)
    """
    jira_base_url = (await configuration.aget('JIRA_URL') or '').rstrip('/')

    created_issues = []
    failed_issues = []
    
    # Create new issues in batches of 50 (Jira bulk API limit)
    for batch in itertools.batched(issues_to_create, 50):
        batch = list(batch)
        try:
            result = await jira_request(
                client,
                method='POST',
                endpoint='/rest/api/3/issue/bulk',
                json={
                    'issueUpdates': [
                        {
                            'fields': {
                                **(extra_fields_by_finding or {}).get(issue['finding'].finding_id, {}),
                                'project': {'id': jira_project},
                                'issuetype': {'id': issue_type},
                                'labels': [
                                    f'sysreptor:finding:{issue["finding"].finding_id}',
                                    *(extra_fields_by_finding or {}).get(issue['finding'].finding_id, {}).get('labels', []),
                                ],
                                'summary': issue['summary'],
                                # Images can only be embedded after they are uploaded as attachments
                                'description': strip_image_placeholders(issue['description']),
                            },
                            'update': {},
                        } for issue in batch
                    ]
                }
            )
            
            # `issues` contains only successes, in request order, with failures removed.
            # Pair them by skipping failedElementNumber indexes; issues[i] is not batch[i].
            failed_indices = set()
            for error in result.get('errors') or []:
                # Error contains 'failedElementNumber' (0-indexed) and 'elementErrors'
                failed_idx = error.get('failedElementNumber', 0)
                in_batch = isinstance(failed_idx, int) and 0 <= failed_idx < len(batch)
                if in_batch:
                    failed_indices.add(failed_idx)
                failed_issues.append({
                    'finding': batch[failed_idx]['finding'].finding_id if in_batch else None,
                    'error': format_jira_errors(error.get('elementErrors')) or 'Unknown error',
                })

            successful_issues = [issue for idx, issue in enumerate(batch) if idx not in failed_indices]
            for issue_data, created in zip(successful_issues, result.get('issues') or [], strict=False):
                created_issues.append({
                    'finding': issue_data['finding'].finding_id,
                    'jira_key': created.get('key'),
                    'jira_url': f"{jira_base_url}/browse/{created.get('key')}",
                })
        except ValidationError as e:
            # Entire batch failed
            error = format_validation_error(e)
            for issue_data in batch:
                failed_issues.append({
                    'finding': issue_data['finding'].finding_id,
                    'error': error,
                })
    
    # Upload images as attachments and embed them inline in the description
    for issue_info in created_issues:
        issue = next((i for i in issues_to_create if i['finding'].finding_id == issue_info['finding']), None)
        if not issue or not get_referenced_image_names(issue['description']):
            continue
        try:
            description = await embed_images(client, issue_info['jira_key'], issue['description'], images_by_name)
            await jira_request(
                client,
                method='PUT',
                endpoint=f"/rest/api/3/issue/{issue_info['jira_key']}",
                json={'fields': {'description': description}},
            )
        except ValidationError as e:
            failed_issues.append({
                'finding': issue_info['finding'],
                'error': f"Issue {issue_info['jira_key']} created, but embedding images failed: {format_validation_error(e)}",
            })
    
    return created_issues, failed_issues


async def get_jira_settings() -> dict:
    """Non-secret plugin settings that control the export defaults."""
    return {
        'default_project': (await configuration.aget('JIRA_DEFAULT_PROJECT') or '').strip(),
        'default_issue_type': (await configuration.aget('JIRA_DEFAULT_ISSUE_TYPE') or '').strip(),
        'selection_mode': await configuration.aget('JIRA_SELECTION_MODE') or 'default',
        'priority_mapping': {level: (await configuration.aget(f'JIRA_PRIORITY_{level.upper()}') or '').strip() for level in SEVERITY_LEVELS},
        'sla_days': await configuration.aget('JIRA_SLA_DAYS') or {},
        'sla_day_mode': await configuration.aget('JIRA_SLA_DAY_MODE') or SlaDayMode.BUSINESS_DAYS,
        'start_date_field': (await configuration.aget('JIRA_START_DATE_FIELD') or '').strip(),
    }


def get_finding_severity(finding) -> str | None:
    data = finding.data
    severity = normalize_severity(get_risk_score_from_data(data).get('level'))
    if not severity and ('cvss' in data or 'severity' in data):
        # Empty CVSS vector: same as the risk level shown in the frontend (score 0 = info)
        severity = 'info'
    return severity


def get_finding_defaults(finding, jira_settings: dict, today=None) -> dict:
    """Severity based values that are set automatically for new Jira issues."""
    today = today or timezone.localdate()
    severity = get_finding_severity(finding)
    sla_days = get_sla_days(jira_settings['sla_days'], severity)
    return {
        'finding': finding.finding_id,
        'severity': severity,
        'priority': jira_settings['priority_mapping'].get(severity) or None if severity else None,
        'sla_days': sla_days,
        'start_date': today,
        'due_date': add_sla_days(today, sla_days, jira_settings['sla_day_mode']) if sla_days is not None else None,
    }


async def fetch_create_meta(client: httpx.AsyncClient, jira_project: str, issue_type: str) -> list[dict]:
    """Fetch the fields available on the create screen of an issue type, following pagination."""
    fields = []
    start_at = 0
    while True:
        data = await jira_request(
            client,
            method='GET',
            endpoint=f'/rest/api/3/issue/createmeta/{jira_project}/issuetypes/{issue_type}',
            params={'startAt': start_at, 'maxResults': 100},
        )
        values = data.get('fields') or data.get('values') or []
        fields.extend(values)
        total = data.get('total')
        start_at += len(values)
        if not values or total is None or start_at >= total:
            break
    return fields


async def fetch_project_issue_types(client: httpx.AsyncClient, jira_project: str) -> tuple[dict, list[dict]]:
    project = await jira_request(client, method='GET', endpoint=f'/rest/api/3/project/{jira_project}')
    issue_types = [
        {'id': it['id'], 'name': it['name']}
        for it in project.get('issueTypes', [])
        if not it.get('subtask')
    ]
    return project, issue_types


async def resolve_default_target(client: httpx.AsyncClient, jira_settings: dict) -> dict | None:
    """Resolve the configured default project key and issue type name to Jira IDs."""
    if not jira_settings['default_project']:
        return None
    project, issue_types = await fetch_project_issue_types(client, jira_settings['default_project'])
    issue_type = None
    if jira_settings['default_issue_type']:
        name = jira_settings['default_issue_type'].lower()
        issue_type = next((it for it in issue_types if it['name'].lower() == name or it['id'] == jira_settings['default_issue_type']), None)
    return {
        'project': {'id': str(project['id']), 'key': project.get('key'), 'name': project.get('name')},
        'issue_type': issue_type,
    }


def build_extra_fields(create_fields: list[dict], extra_fields: dict, finding_defaults: dict) -> dict:
    """
    Build the Jira "fields" payload for one issue from the values entered in the export form
    and the automatic values (start date, due date, priority) of the finding.
    Explicitly entered values take precedence over automatic values.
    """
    out = {}
    fields_by_key = {f['key']: f for f in create_fields}
    for key, value in (extra_fields or {}).items():
        field = fields_by_key.get(key)
        if not field:
            raise ValidationError(f'Field "{key}" cannot be set for this issue type.')
        try:
            jira_value = to_jira_value(field, value)
        except ValueError as e:
            raise ValidationError(str(e)) from e
        if jira_value is not None:
            out[key] = jira_value

    for field in create_fields:
        if field['key'] in out or not field.get('auto'):
            continue
        if field['auto'] == AutoValue.START_DATE:
            out[field['key']] = finding_defaults['start_date'].isoformat()
        elif field['auto'] == AutoValue.DUE_DATE and finding_defaults.get('due_date'):
            out[field['key']] = finding_defaults['due_date'].isoformat()
        elif field['auto'] == AutoValue.PRIORITY and (priority_id := resolve_priority_id(create_fields, finding_defaults.get('priority'))):
            out[field['key']] = {'id': priority_id}
    return out


async def search_users(client: httpx.AsyncClient, jira_project: str, query: str, field: str | None = None) -> list[dict]:
    if field in [None, '', 'assignee'] or not query:
        endpoint = '/rest/api/3/user/assignable/search'
        params = {'project': jira_project, 'query': query or '', 'maxResults': 50}
    else:
        endpoint = '/rest/api/3/user/search'
        params = {'query': query, 'maxResults': 50}
    users = await jira_request(client, method='GET', endpoint=endpoint, params=params) or []
    return [
        {'accountId': u['accountId'], 'displayName': u.get('displayName') or u['accountId']}
        for u in users
        if u.get('accountId') and u.get('active', True) and u.get('accountType', 'atlassian') == 'atlassian'
    ]


async def search_teams(client: httpx.AsyncClient, jira_project: str, field: str, query: str) -> list[dict]:
    """
    Jira has no public REST API to list teams without the organization ID.
    Collect the teams used in recent issues of the project instead.
    """
    if not field.startswith('customfield_') or not field.removeprefix('customfield_').isdigit():
        raise ValidationError('Invalid team field')
    result = await jira_request(
        client,
        method='POST',
        endpoint='/rest/api/3/search/jql',
        json={
            'jql': f'project = {quote_jql_string(jira_project)} AND cf[{field.removeprefix("customfield_")}] is not EMPTY ORDER BY updated DESC',
            'fields': [field],
            'maxResults': 100,
        },
    )
    teams = {}
    for issue in result.get('issues') or []:
        value = (issue.get('fields') or {}).get(field)
        if isinstance(value, dict) and value.get('id'):
            teams.setdefault(str(value['id']), str(value.get('name') or value.get('title') or value['id']))
    query = (query or '').lower()
    return sorted(
        [{'id': k, 'name': v} for k, v in teams.items() if query in v.lower()],
        key=lambda t: t['name'].lower(),
    )


def validate_jira_project_param(value: str | None, name='jira_project') -> str:
    if not value:
        raise ValidationError(f'{name} query parameter is required')
    try:
        validate_jira_project_id_or_key(value)
    except DjangoValidationError as e:
        raise ValidationError(e.messages) from e
    return value


def validate_jira_id_param(value: str | None, name: str) -> str:
    return validate_jira_project_param(value, name=name)



class JiraPermissions(ProjectSubresourcePermissions):
    def has_permission(self, request, view):
        return ProjectPermissions.has_export_permissions(project=view.get_project(), user=request.user)


class JiraExportViewSet(ProjectSubresourceMixin, ViewSetAsync):
    permission_classes = api_settings.DEFAULT_PERMISSION_CLASSES + [JiraPermissions]
    queryset = PentestProject.objects.none()

    @extend_schema(responses=JiraProjectsResponseSerializer)
    @action(detail=False, methods=['get'])
    async def projects(self, request, *args, **kwargs):
        await sync_to_async(self.get_project)()

        async with httpx.AsyncClient() as client:
            projects = await fetch_jira_projects(client)
            return Response({'projects': projects})
        
    @extend_schema(responses=JiraSettingsResponseSerializer)
    @action(detail=False, methods=['get'], url_path='settings', url_name='settings')
    async def export_settings(self, request, *args, **kwargs):
        """Export defaults and the automatic values (priority, start and due date) of each finding."""
        project = await sync_to_async(self.get_project)()
        jira_settings = await get_jira_settings()
        today = timezone.localdate()
        findings = [get_finding_defaults(f, jira_settings, today=today) async for f in project.findings.all()]
        findings = [f | {
            'start_date': f['start_date'].isoformat(),
            'due_date': f['due_date'].isoformat() if f['due_date'] else None,
        } for f in findings]

        default_target = None
        if jira_settings['selection_mode'] != 'manual' and jira_settings['default_project']:
            async with httpx.AsyncClient() as client:
                try:
                    default_target = await resolve_default_target(client, jira_settings)
                except ValidationError as e:
                    default_target = {'error': f'Default Jira project "{jira_settings["default_project"]}" not found: {format_validation_error(e)}'}

        return Response({
            'selection_mode': jira_settings['selection_mode'],
            'default_project': jira_settings['default_project'],
            'default_issue_type': jira_settings['default_issue_type'],
            'default_target': default_target,
            'sla_day_mode': jira_settings['sla_day_mode'],
            'findings': findings,
        })

    @extend_schema(parameters=[OpenApiParameter(name='jira_project', type=str, location=OpenApiParameter.QUERY, required=True)], responses=JiraIssueTypesResponseSerializer)
    @action(detail=False, methods=['get'])
    async def issuetypes(self, request, *args, **kwargs):
        await sync_to_async(self.get_project)()
        jira_project = validate_jira_project_param(request.query_params.get('jira_project'))

        async with httpx.AsyncClient() as client:
            _, issue_types = await fetch_project_issue_types(client, jira_project)
            return Response({'issueTypes': issue_types})

    @extend_schema(parameters=[
        OpenApiParameter(name='jira_project', type=str, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter(name='issue_type', type=str, location=OpenApiParameter.QUERY, required=True),
    ], responses=JiraCreateFieldsResponseSerializer)
    @action(detail=False, methods=['get'])
    async def createfields(self, request, *args, **kwargs):
        """Fields that can be set when creating issues of the selected issue type."""
        await sync_to_async(self.get_project)()
        jira_project = validate_jira_project_param(request.query_params.get('jira_project'))
        issue_type = validate_jira_id_param(request.query_params.get('issue_type'), 'issue_type')
        jira_settings = await get_jira_settings()

        async with httpx.AsyncClient() as client:
            raw_fields = await fetch_create_meta(client, jira_project, issue_type)
        fields = parse_create_fields(raw_fields, start_date_field=jira_settings['start_date_field'])
        return Response({
            'fields': fields,
            'unsupported_required': get_unsupported_required_fields(raw_fields),
        })

    @extend_schema(parameters=[
        OpenApiParameter(name='jira_project', type=str, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter(name='field', type=str, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(name='query', type=str, location=OpenApiParameter.QUERY, required=False),
    ])
    @action(detail=False, methods=['get'])
    async def users(self, request, *args, **kwargs):
        await sync_to_async(self.get_project)()
        jira_project = validate_jira_project_param(request.query_params.get('jira_project'))
        async with httpx.AsyncClient() as client:
            users = await search_users(client, jira_project, request.query_params.get('query', ''), field=request.query_params.get('field'))
        return Response({'users': users})

    @extend_schema(parameters=[
        OpenApiParameter(name='jira_project', type=str, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter(name='field', type=str, location=OpenApiParameter.QUERY, required=True),
        OpenApiParameter(name='query', type=str, location=OpenApiParameter.QUERY, required=False),
    ])
    @action(detail=False, methods=['get'])
    async def teams(self, request, *args, **kwargs):
        await sync_to_async(self.get_project)()
        jira_project = validate_jira_project_param(request.query_params.get('jira_project'))
        field = request.query_params.get('field') or ''
        async with httpx.AsyncClient() as client:
            try:
                teams = await search_teams(client, jira_project, field, request.query_params.get('query', ''))
            except ValidationError:
                if field and not field.startswith('customfield_'):
                    raise
                teams = []
        return Response({'teams': teams})

    @action(detail=False, methods=['post'], serializer_class=JiraExportSerializer)
    async def export(self, request, *args, **kwargs):
        serializer = await self.aget_valid_serializer(data=request.data)
        validated_data = serializer.validated_data
        project = serializer.context['project']
        jira_settings = await get_jira_settings()
        images_by_name = {}
        async for image in project.images.all():
            # Same normalization as the description URL, so the stored file is found under the name Jira accepts.
            if key := image_name_from_url(f'{SYSREPTOR_IMAGE_PREFIX}{image.name}'):
                images_by_name.setdefault(key, image)

        async with httpx.AsyncClient() as client:
            jira_project = validated_data['jira_project']
            issue_type = validated_data['issue_type']
            if jira_settings['selection_mode'] == 'locked' and jira_settings['default_project']:
                # Prevent creating issues in other projects than the configured one
                default_target = await resolve_default_target(client, jira_settings)
                allowed_projects = {default_target['project']['id'], default_target['project']['key']}
                if jira_project not in allowed_projects or \
                   (default_target['issue_type'] and issue_type != default_target['issue_type']['id']):
                    raise ValidationError('Exporting is only allowed to the configured default Jira project and issue type.')

            # Fields of the create screen: validate extra fields and set automatic values
            create_fields = parse_create_fields(
                await fetch_create_meta(client, jira_project, issue_type),
                start_date_field=jira_settings['start_date_field'],
            )
            today = timezone.localdate()
            extra_fields_by_finding = {}
            for issue in validated_data['issues']:
                finding_defaults = get_finding_defaults(issue['finding'], jira_settings, today=today)
                extra_fields_by_finding[issue['finding'].finding_id] = build_extra_fields(
                    create_fields, validated_data.get('extra_fields') or {}, finding_defaults)

            # Search for existing issues
            existing_issues, issues_to_create = await search_existing_issues(
                client,
                jira_project,
                validated_data['issues']
            )

            # Update existing issues (only if changed)
            # Only summary and description are updated. Fields like due date, priority or assignee
            # may have been changed in Jira and are not overwritten.
            updated_issues, unchanged_issues, failed_issues = await update_jira_issues(client, existing_issues, images_by_name)

            # Create new issues
            create_results = await create_jira_issues(
                client,
                issues_to_create,
                jira_project,
                issue_type,
                images_by_name,
                extra_fields_by_finding=extra_fields_by_finding,
            )
            created_issues = create_results[0]
            failed_issues.extend(create_results[1])

        return Response({
            'created': created_issues,
            'updated': updated_issues,
            'unchanged': unchanged_issues,
            'failed': failed_issues,
        })


async def fetch_priority_names(client: httpx.AsyncClient) -> list[str]:
    """All priorities of the Jira instance (used when no project and issue type is selected)."""
    names = []
    start_at = 0
    while True:
        data = await jira_request(client, method='GET', endpoint='/rest/api/3/priority/search', params={'startAt': start_at, 'maxResults': 100})
        values = data.get('values') or []
        names.extend(p['name'] for p in values if p.get('name'))
        if data.get('isLast', True) or not values:
            break
        start_at += len(values)
    return names


class JiraConfigurationViewSet(ViewSetAsync):
    """
    Configuration helper for the settings page (admins only):
    test the connection with the entered (unsaved) values and load choices for the Jira default fields.
    """
    permission_classes = api_settings.DEFAULT_PERMISSION_CLASSES + [IsAdmin]

    async def _set_credentials_override(self, values: dict):
        stored_url = (await configuration.aget('JIRA_URL') or '').rstrip('/')
        url = (values.get('JIRA_URL') or '').strip().rstrip('/')
        username = (values.get('JIRA_USERNAME') or '').strip()
        api_token = values.get('JIRA_API_TOKEN') or ''
        if api_token == REDACTED:
            api_token = ''
        if url and url != stored_url and not api_token:
            # Never send the stored API token to another server
            raise ValidationError('Enter the API token to connect to a different Jira URL.')
        self._override_token = jira_credentials_override.set({
            k: v for k, v in {'url': url, 'username': username, 'api_token': api_token}.items() if v
        })

    def finalize_response(self, request, response, *args, **kwargs):
        if token := getattr(self, '_override_token', None):
            jira_credentials_override.reset(token)
            self._override_token = None
        return super().finalize_response(request, response, *args, **kwargs)

    @extend_schema(request=JiraConfigurationTestSerializer)
    @action(detail=False, methods=['post'])
    async def test(self, request, *args, **kwargs):
        serializer = JiraConfigurationTestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        await self._set_credentials_override(serializer.validated_data['values'])
        async with httpx.AsyncClient() as client:
            try:
                myself = await jira_request(client, method='GET', endpoint='/rest/api/3/myself')
                projects = await fetch_jira_projects(client)
            except ValidationError as e:
                return Response({'success': False, 'message': format_validation_error(e)})
        user = (myself or {}).get('displayName') or (myself or {}).get('emailAddress') or 'unknown user'
        return Response({'success': True, 'message': f'Connected as {user} ({len(projects)} projects)'})

    @extend_schema(request=JiraConfigurationChoicesSerializer)
    @action(detail=False, methods=['post'])
    async def choices(self, request, *args, **kwargs):
        serializer = JiraConfigurationChoicesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        field = serializer.validated_data['field']
        values = serializer.validated_data['values']
        await self._set_credentials_override(values)

        jira_project = (values.get('JIRA_DEFAULT_PROJECT') or '').strip()
        issue_type_name = (values.get('JIRA_DEFAULT_ISSUE_TYPE') or '').strip().lower()
        async with httpx.AsyncClient() as client:
            try:
                if field == 'JIRA_DEFAULT_PROJECT':
                    projects = sorted(await fetch_jira_projects(client), key=lambda p: p['name'].lower())
                    return Response({'choices': [{'value': p['key'], 'title': f"{p['name']} ({p['key']})"} for p in projects]})

                if not jira_project:
                    if field.startswith('JIRA_PRIORITY_'):
                        return Response({'choices': [{'value': n, 'title': n} for n in await fetch_priority_names(client)]})
                    return Response({'choices': []})
                validate_jira_project_param(jira_project)
                _, issue_types = await fetch_project_issue_types(client, jira_project)
                if field == 'JIRA_DEFAULT_ISSUE_TYPE':
                    return Response({'choices': [{'value': it['name'], 'title': it['name']} for it in issue_types]})

                issue_type = next((it for it in issue_types if it['name'].lower() == issue_type_name), None)
                if not issue_type:
                    if field.startswith('JIRA_PRIORITY_'):
                        return Response({'choices': [{'value': n, 'title': n} for n in await fetch_priority_names(client)]})
                    return Response({'choices': []})
                raw_fields = await fetch_create_meta(client, jira_project, issue_type['id'])
                fields = parse_create_fields(raw_fields)
                if field.startswith('JIRA_PRIORITY_'):
                    priority_field = next((f for f in fields if f['key'] == 'priority'), None)
                    return Response({'choices': [{'value': o['title'], 'title': o['title']} for o in (priority_field or {}).get('options', [])]})
                if field == 'JIRA_START_DATE_FIELD':
                    detected = next((f for f in fields if f['auto'] == AutoValue.START_DATE), None)
                    return Response({'choices': [
                        {'value': '', 'title': f"Auto-detect ({detected['name']})" if detected else 'Auto-detect ("Start date")'},
                        *[{'value': f['key'], 'title': f"{f['name']} ({f['key']})"} for f in fields if f['control'] == 'date' and f['key'] != 'duedate'],
                    ]})
            except ValidationError as e:
                return Response({'choices': [], 'error': format_validation_error(e)})
        raise ValidationError(f'No choices available for field {field}')
