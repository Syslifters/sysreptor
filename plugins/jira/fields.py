"""
Parse Jira create metadata into a small set of form controls
and convert the values entered in the export form back into the Jira REST API format.
"""
import datetime

from django.utils import timezone

# Fields that are always set by the export itself (or not settable at all)
MANAGED_FIELDS = {
    'summary', 'description', 'project', 'issuetype', 'attachment', 'issuelinks',
    'reporter', 'parent', 'timetracking', 'worklog', 'comment', 'watches', 'votes',
    'environment', 'security',
}

TEAM_CUSTOM_TYPES = {
    'com.atlassian.jira.plugin.system.customfieldtypes:atlassian-team',
    'com.atlassian.teams:rm-teams-custom-field-team',
}
START_DATE_NAMES = {'start date', 'start', 'startdate'}
TEXT_CUSTOM_TYPES = {
    None,
    'com.atlassian.jira.plugin.system.customfieldtypes:textfield',
    'com.atlassian.jira.plugin.system.customfieldtypes:url',
}
TEXTAREA_CUSTOM_TYPES = {
    'com.atlassian.jira.plugin.system.customfieldtypes:textarea',
}
CASCADING_CUSTOM_TYPES = {
    'com.atlassian.jira.plugin.system.customfieldtypes:cascadingselect',
}


class Control:
    USER = 'user'
    SELECT = 'select'
    MULTISELECT = 'multiselect'
    DATE = 'date'
    LABELS = 'labels'
    TEAM = 'team'
    TEXT = 'text'
    NUMBER = 'number'
    MULTIUSER = 'multiuser'
    DATETIME = 'datetime'
    TEXTAREA = 'textarea'
    CASCADING = 'cascading'


class AutoValue:
    START_DATE = 'start_date'
    DUE_DATE = 'due_date'
    PRIORITY = 'priority'


def _option(value: dict) -> dict | None:
    if not isinstance(value, dict) or value.get('disabled') or 'id' not in value:
        return None
    title = value.get('name') or value.get('value') or value.get('label') or str(value['id'])
    return {'value': str(value['id']), 'title': str(title)}


def get_field_control(field: dict) -> str | None:
    """
    Map a Jira create field to a form control based on its schema.
    Returns None for field types that cannot be entered in the export form.
    """
    schema = field.get('schema') or {}
    field_type = schema.get('type')
    items = schema.get('items')
    system = schema.get('system')
    custom = schema.get('custom')

    if custom in TEAM_CUSTOM_TYPES or field_type == 'team':
        return Control.TEAM
    if custom in CASCADING_CUSTOM_TYPES or field_type == 'option-with-child':
        return Control.CASCADING if field.get('allowedValues') else None
    if field_type == 'user':
        return Control.USER
    if field_type in ['priority', 'option', 'version', 'resolution', 'component']:
        return Control.SELECT if field.get('allowedValues') else None
    if field_type == 'array':
        if system == 'labels' or field.get('fieldId') == 'labels' or (items == 'string' and custom == 'com.atlassian.jira.plugin.system.customfieldtypes:labels'):
            return Control.LABELS
        if items in ['option', 'component', 'version'] and field.get('allowedValues'):
            return Control.MULTISELECT
        if items == 'user':
            return Control.MULTIUSER
        return None
    if field_type == 'date':
        return Control.DATE
    if field_type == 'datetime':
        return Control.DATETIME
    if field_type == 'string' and not field.get('allowedValues'):
        if custom in TEXT_CUSTOM_TYPES:
            return Control.TEXT
        if custom in TEXTAREA_CUSTOM_TYPES:
            return Control.TEXTAREA
        return None
    if field_type == 'number':
        return Control.NUMBER
    return None


def _cascading_options(values: list) -> list[dict]:
    """Flatten cascading select values to "Parent / Child" options with value "<parent-id>:<child-id>"."""
    out = []
    for parent in values or []:
        if not (p := _option(parent)):
            continue
        out.append(p)
        for child in parent.get('children') or []:
            if c := _option(child):
                out.append({'value': f"{p['value']}:{c['value']}", 'title': f"{p['title']} / {c['title']}"})
    return out


def find_start_date_field(fields: list[dict], configured: str | None = None) -> str | None:
    """Find the "Start date" field: configured field ID or name, otherwise auto-detect by name."""
    date_fields = [f for f in fields if (f.get('schema') or {}).get('type') == 'date' and f.get('fieldId') != 'duedate']
    if configured:
        configured = configured.strip().lower()
        for f in date_fields:
            if configured in [str(f.get('fieldId', '')).lower(), str(f.get('key', '')).lower(), str(f.get('name', '')).strip().lower()]:
                return f['fieldId']
        return None
    for f in date_fields:
        if str(f.get('name', '')).strip().lower() in START_DATE_NAMES:
            return f['fieldId']
    return None


def parse_create_fields(fields: list[dict], start_date_field: str | None = None) -> list[dict]:
    """Convert Jira createmeta fields into form field descriptors."""
    start_date_field_id = find_start_date_field(fields, configured=start_date_field)
    out = []
    for f in fields:
        field_id = f.get('fieldId') or f.get('key')
        if not field_id or field_id in MANAGED_FIELDS:
            continue
        control = get_field_control(f)
        if not control:
            continue

        auto = None
        if field_id == 'priority':
            auto = AutoValue.PRIORITY
        elif field_id == 'duedate':
            auto = AutoValue.DUE_DATE
        elif field_id == start_date_field_id:
            auto = AutoValue.START_DATE

        field_info = {
            'key': field_id,
            'name': f.get('name') or field_id,
            'required': bool(f.get('required')) and not f.get('hasDefaultValue'),
            'control': control,
            'auto': auto,
            'schema_type': (f.get('schema') or {}).get('type'),
        }
        if control in [Control.SELECT, Control.MULTISELECT]:
            field_info['options'] = list(filter(None, map(_option, f.get('allowedValues') or [])))
        elif control == Control.CASCADING:
            field_info['options'] = _cascading_options(f.get('allowedValues'))
        out.append(field_info)

    # Show automatically filled fields and required fields first
    out.sort(key=lambda f: (f['auto'] is None, not f['required'], f['name'].lower()))
    return out


def get_unsupported_required_fields(fields: list[dict]) -> list[dict]:
    """Required fields of the create screen that cannot be set by the export (Jira will reject new issues)."""
    return [
        {'key': f.get('fieldId') or f.get('key'), 'name': f.get('name') or f.get('fieldId')}
        for f in fields
        if f.get('required') and not f.get('hasDefaultValue')
        and (f.get('fieldId') or f.get('key')) not in MANAGED_FIELDS
        and not get_field_control(f)
    ]


def text_to_adf(text: str) -> dict:
    """Plain text to an Atlassian Document Format document (one paragraph per line)."""
    return {
        'type': 'doc',
        'version': 1,
        'content': [
            {'type': 'paragraph', 'content': [{'type': 'text', 'text': line}] if line else []}
            for line in str(text).splitlines() or ['']
        ],
    }


def resolve_priority_id(fields: list[dict], priority_name: str | None) -> str | None:
    """Find the ID of a Jira priority by name (case-insensitive) in the parsed fields."""
    if not priority_name:
        return None
    priority_field = next((f for f in fields if f['key'] == 'priority'), None)
    if not priority_field:
        return None
    priority_name = priority_name.strip().lower()
    for o in priority_field.get('options') or []:
        if o['title'].strip().lower() == priority_name or o['value'] == priority_name:
            return o['value']
    return None


def _is_empty(value) -> bool:
    return value is None or value == '' or (isinstance(value, (list, dict)) and len(value) == 0)


def to_jira_value(field: dict, value):
    """Convert a form value into the Jira REST API representation. Raises ValueError on invalid input."""
    if _is_empty(value):
        return None
    control = field['control']
    if control == Control.USER:
        return {'accountId': str(value)}
    elif control == Control.SELECT:
        value = str(value)
        if field.get('options') and value not in {o['value'] for o in field['options']}:
            raise ValueError(f'Invalid value for field "{field["name"]}"')
        return {'id': value}
    elif control == Control.MULTISELECT:
        values = [str(v) for v in (value if isinstance(value, list) else [value])]
        allowed = {o['value'] for o in field.get('options') or []}
        if allowed and any(v not in allowed for v in values):
            raise ValueError(f'Invalid value for field "{field["name"]}"')
        return [{'id': v} for v in values]
    elif control == Control.DATE:
        if isinstance(value, (datetime.date, datetime.datetime)):
            return value.strftime('%Y-%m-%d')
        try:
            return datetime.date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError as e:
            raise ValueError(f'Invalid date for field "{field["name"]}"') from e
    elif control == Control.LABELS:
        values = value if isinstance(value, list) else [value]
        labels = []
        for v in values:
            v = str(v).strip()
            if not v:
                continue
            if any(c.isspace() for c in v):
                raise ValueError(f'Labels cannot contain spaces: "{v}"')
            labels.append(v)
        return labels or None
    elif control == Control.TEAM:
        return str(value.get('id') if isinstance(value, dict) else value)
    elif control == Control.TEXT:
        return str(value)
    elif control == Control.MULTIUSER:
        values = value if isinstance(value, list) else [value]
        return [{'accountId': str(v)} for v in values if v] or None
    elif control == Control.DATETIME:
        try:
            dt = value if isinstance(value, datetime.datetime) else datetime.datetime.fromisoformat(str(value))
        except ValueError as e:
            raise ValueError(f'Invalid date and time for field "{field["name"]}"') from e
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt)
        return dt.strftime('%Y-%m-%dT%H:%M:%S.000%z')
    elif control == Control.TEXTAREA:
        return text_to_adf(value)
    elif control == Control.CASCADING:
        value = str(value)
        if field.get('options') and value not in {o['value'] for o in field['options']}:
            raise ValueError(f'Invalid value for field "{field["name"]}"')
        parent, _, child = value.partition(':')
        return {'id': parent, 'child': {'id': child}} if child else {'id': parent}
    elif control == Control.NUMBER:
        try:
            return float(value)
        except (TypeError, ValueError) as e:
            raise ValueError(f'Invalid number for field "{field["name"]}"') from e
    return None
