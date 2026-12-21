import json
import time
from datetime import timedelta
from uuid import uuid4

import pytest
from django.test import override_settings

from sysreptor.pentests.fielddefinition.predefined_fields import FINDING_FIELDS_CORE
from sysreptor.pentests.models import CommentStatus, ReviewStatus
from sysreptor.pentests.rendering.error_messages import (
    ErrorMessage,
    MessageLevel,
    MessageLocationInfo,
    MessageLocationType,
)
from sysreptor.tests.mock import (
    create_comment,
    create_finding,
    create_project,
    create_project_type,
    create_user,
    update,
)
from sysreptor.utils.fielddefinition.json_schema import validate_json_schemas_in_subprocess
from sysreptor.utils.fielddefinition.regex_pattern import match_regex_in_subprocess
from sysreptor.utils.fielddefinition.types import (
    CvssField,
    CvssVersion,
    FieldDefinition,
    JsonField,
    NumberField,
    StringField,
    serialize_field_definition,
)
from sysreptor.utils.fielddefinition.utils import HandleUndefinedFieldsOptions, ensure_defined_structure
from sysreptor.utils.utils import get_key_or_attr

pytestmark = pytest.mark.django_db


def assertContainsCheckResults(actual, expected):
    for e in expected:
        for a in actual:
            if (not e.message or e.message == a.message) and e.location.type == a.location.type and e.location.id == a.location.id and e.location.path == a.location.path:
                break
        else:
            pytest.fail(f'{e} not in check results')


def assertNotContainsCheckResults(actual, expected):
    for e in expected:
        for a in actual:
            if (not e.message or e.message == a.message) and e.location.type == a.location.type and e.location.id == a.location.id and e.location.path == a.location.path:
                pytest.fail(f'{e} in check results')


def set_all_required(definiton, required):
    if isinstance(definiton, list):
        for f in definiton:
            set_all_required(f, required)
    elif isinstance(definiton, dict):
        if definiton.get('type'):
            definiton['required'] = required

        if definiton.get('fields'):
            set_all_required(definiton['fields'], required)
        elif definiton.get('properties'):
            set_all_required(definiton['properties'], required)
        elif definiton.get('items'):
            set_all_required(definiton['items'], required)


def test_check_todo():
    todo_fields = {
        'field_string': 'TODO: content',
        'field_markdown': 'Multiline markdown \nwith ![image](To-do) in markdown\n\n* item1\n* TODO: more items',
        'field_list': ['item1', 'ToDo: more items'],
        'field_object': {'nested1': 'nested To-Do in object'},
        'field_list_objects': [{'nested1': 'TODO'}],
    }
    todo_field_paths = ['field_string', 'field_markdown', 'field_list[1]',
                        'field_object.nested1', 'field_list_objects[0].nested1']
    project_type = create_project_type()
    project = create_project(
        project_type=project_type,
        report_data=ensure_defined_structure(value=todo_fields, definition=project_type.all_report_fields_obj),
    )
    finding = create_finding(
        project=project,
        data=ensure_defined_structure(value=todo_fields, definition=project_type.finding_fields_obj),
    )

    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved TODO', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id='other', path=p))
        for p in todo_field_paths
    ] + [
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved TODO', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path=p))
        for p in todo_field_paths
    ])


def test_check_todo_large_text():
    p = create_project(findings_kwargs=[])
    create_finding(project=p, data={'title': 'TODO' * 500_000})

    start = time.monotonic()
    msg = next(m for m in p.perform_checks() if m.message == 'Unresolved TODO')
    assert time.monotonic() - start < 5
    assert len(msg.details) < 200 * (10 + 1)


def test_check_empty():
    empty_fields = {
        'field_string': '',
        'field_markdown': '',
        'field_json': '',
        'field_int': None,
        'field_date': None,
        'field_enum': None,
        'field_user': None,
        'field_list': [],
        'field_object': {'nested1': ''},
        'field_list_objects': [{'nested1': ''}],
    }
    empty_field_paths = [
        'field_string', 'field_markdown', 'field_json', 'field_int', 'field_date', 'field_enum', 'field_user',
        'field_list', 'field_object.nested1', 'field_list_objects[0].nested1',
    ]
    project_type = create_project_type()
    set_all_required(project_type.report_sections, True)
    set_all_required(project_type.finding_fields, True)
    project_type.save()
    project = create_project(
        project_type=project_type,
        report_data=ensure_defined_structure(value=empty_fields, definition=project_type.all_report_fields_obj, handle_undefined=HandleUndefinedFieldsOptions.FILL_NONE),
    )
    finding = create_finding(
        project=project,
        data=ensure_defined_structure(value=empty_fields, definition=project_type.finding_fields_obj, handle_undefined=HandleUndefinedFieldsOptions.FILL_NONE),
    )

    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Empty field', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id='other', path=p))
        for p in empty_field_paths
    ] + [
        ErrorMessage(level=MessageLevel.WARNING, message='Empty field', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path=p))
        for p in empty_field_paths
    ])


def test_check_empty_not_required():
    empty_fields = {
        'field_string': '',
        'field_markdown': '',
        'field_json': '',
        'field_int': None,
        'field_date': None,
        'field_enum': None,
        'field_user': None,
        'field_list': [],
        'field_object': {'nested1': ''},
        'field_list_objects': [{'nested1': ''}],
    }
    empty_field_paths = [
        'field_string', 'field_markdown', 'field_json', 'field_int', 'field_date', 'field_enum', 'field_user',
        'field_list', 'field_object.nested1', 'field_list_objects[0].nested1',
    ]
    project_type = create_project_type()
    set_all_required(project_type.report_sections, False)
    set_all_required(project_type.finding_fields, False)
    project_type.save()
    project = create_project(
        project_type=project_type,
        report_data=ensure_defined_structure(value=empty_fields, definition=project_type.all_report_fields_obj),
    )
    finding = create_finding(
        project=project,
        data=ensure_defined_structure(value=empty_fields, definition=project_type.finding_fields_obj),
    )

    assertNotContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Empty field', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id='other', path=p))
        for p in empty_field_paths
    ] + [
        ErrorMessage(level=MessageLevel.WARNING, message='Empty field', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path=p))
        for p in empty_field_paths
    ])


def test_invalid_cvss():
    project = create_project()
    finding_valid1 = create_finding(
        project=project, data={'cvss': 'CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H'})
    finding_valid2 = create_finding(
        project=project, data={'cvss': 'AV:N/AC:L/Au:N/C:C/I:C/A:C'})
    finding_valid3 = create_finding(project=project, data={'cvss': 'n/a'})
    finding_invalid1 = create_finding(
        project=project, data={'cvss': 'CVSS:3.1/asdf'})
    finding_invalid2 = create_finding(
        project=project, data={'cvss': 'invalid CVSS'})

    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Invalid CVSS vector', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=f.finding_id, path='cvss'))
        for f in [finding_invalid1, finding_invalid2]
    ])
    assertNotContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Invalid CVSS vector', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=f.finding_id, path='cvss'))
        for f in [finding_valid1, finding_valid2, finding_valid3]
    ])


@pytest.mark.parametrize(('expected', 'cvss_version', 'cvss_vector'), [
    (True, None, 'CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:H/SI:H/SA:H'),
    (True, None, 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H'),
    (True, None, 'CVSS:3.0/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H'),
    (True, None, 'AV:N/AC:L/Au:N/C:C/I:C/A:C'),
    (True, None, 'n/a'),
    (True, 'CVSS:4.0', 'CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:H/SI:H/SA:H'),
    (False, 'CVSS:4.0', 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H'),
    (True, 'CVSS:4.0', 'n/a'),
    (True, 'CVSS:3.1', 'CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:H/I:H/A:H'),
    (False, 'CVSS:3.1', 'CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:H/SI:H/SA:H'),
])
def test_invalid_cvss_version(expected, cvss_version, cvss_vector):
    project = create_project(findings_kwargs=[], project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        CvssField(id='cvss', cvss_version=CvssVersion(cvss_version)),
    ]))))
    finding = create_finding(project=project, data={'cvss': cvss_vector})

    check_res = project.perform_checks()
    msg = ErrorMessage(level=MessageLevel.WARNING, message='Invalid CVSS version', location=MessageLocationInfo(
        type=MessageLocationType.FINDING, id=finding.finding_id, path='cvss'))
    if expected:
        assertNotContainsCheckResults(check_res, [msg])
    else:
        assertContainsCheckResults(check_res, [msg])


def test_review_status():
    project = create_project()
    finding_valid = create_finding(project=project, status=ReviewStatus.FINISHED)
    finding_invalid1 = create_finding(project=project, status=ReviewStatus.IN_PROGRESS)
    finding_invalid2 = create_finding(project=project, status=ReviewStatus.READY_FOR_REVIEW)
    finding_invalid3 = create_finding(project=project, status=ReviewStatus.NEEDS_IMPROVEMENT)

    section_valid = update(project.sections.first(), status=ReviewStatus.FINISHED)
    section_invalid = update(project.sections.exclude(id=section_valid.id).first(), status=ReviewStatus.IN_PROGRESS)

    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Status is not "finished"',
                     location=MessageLocationInfo(type=MessageLocationType.FINDING, id=f.finding_id))
        for f in [finding_invalid1, finding_invalid2, finding_invalid3]
    ] + [
        ErrorMessage(level=MessageLevel.WARNING, message='Status is not "finished"',
                     location=MessageLocationInfo(type=MessageLocationType.SECTION, id=s.section_id))
        for s in [section_invalid]
    ])
    assertNotContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Status is not "finished"', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding_valid.finding_id)),
        ErrorMessage(level=MessageLevel.WARNING, message='Status is not "finished"', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id=section_valid.section_id)),
    ])


@pytest.mark.parametrize(('pattern', 'value', 'expected'), [
    (r'^[a-z]+$', 'abc', True),
    (r'^[a-z]+$', 'abc123', False),
    (r'^([a-$', 'abc', 'error'),
    (r'(?=.*\d).{8,}$', 'abcdefg1', True),
])
def test_regex_check(pattern, value, expected):
    p = create_project(project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        StringField(id='field_regex', pattern=pattern),
    ]))), findings_kwargs=[])
    f = create_finding(project=p, data={'field_regex': value})

    check_res = p.perform_checks()
    msg_invalid = ErrorMessage(level=MessageLevel.WARNING, message='Invalid format', location=MessageLocationInfo(
        type=MessageLocationType.FINDING, id=f.finding_id, path='field_regex'))
    msg_error = ErrorMessage(level=MessageLevel.ERROR, message='Invalid regex pattern', location=MessageLocationInfo(
        type=MessageLocationType.FINDING, id=f.finding_id, path='field_regex'))
    assertContainsCheckResults(check_res, ([msg_invalid] if expected is False else [
    ]) + ([msg_error] if expected == 'error' else []))
    assertNotContainsCheckResults(check_res, ([msg_invalid] if expected is not False else [
    ]) + ([msg_error] if expected != 'error' else []))


@override_settings(REGEX_VALIDATION_TIMEOUT=timedelta(milliseconds=0.000001))
def test_regex_timeout():
    p = create_project(project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        StringField(id='field_regex', pattern=r'^[a-z]+$'),
    ]))), findings_kwargs=[])
    f = create_finding(project=p, data={'field_regex': 'abc'})
    assertContainsCheckResults(p.perform_checks(), [
        ErrorMessage(level=MessageLevel.ERROR, message='Regex timeout', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=f.finding_id, path='field_regex')),
    ])


@pytest.mark.parametrize(('pattern', 'value'), [
    (r'^(a+)+$', 'a' * 40 + '!'),  # Slow matching: backtracking
    ('a?' * 1_000_000, 'a'),  # Slow compilation
])
def test_regex_dos(pattern, value):
    start = time.monotonic()
    res = match_regex_in_subprocess([('a', 'a'), (value, pattern)], timeout=0.5)
    assert [r.status for r in res] == ['match', 'limit_exceeded']
    assert time.monotonic() - start < 2


@pytest.mark.parametrize(('kwargs', 'value', 'expected'), [
    ({'minimum': None, 'maximum': None}, 0, True),
    ({'minimum': None, 'maximum': None}, -1, True),
    ({'minimum': None, 'maximum': None}, 1, True),
    ({'minimum': 1, 'maximum': None}, 1, True),
    ({'minimum': 1, 'maximum': None}, 0, False),
    ({'minimum': None, 'maximum': 2}, 1, True),
    ({'minimum': None, 'maximum': 2}, 3, False),
    ({'minimum': 1, 'maximum': 5}, 3, True),
])
def test_check_number_range(kwargs, value, expected):
    p = create_project(project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        NumberField(id='field_number', **kwargs),
    ]))), findings_kwargs=[])
    f = create_finding(project=p, data={'field_number': value})

    check_res = p.perform_checks()
    msg = ErrorMessage(level=MessageLevel.WARNING, message='Number out of range', location=MessageLocationInfo(
        type=MessageLocationType.FINDING, id=f.finding_id, path='field_number'))
    if expected:
        assertNotContainsCheckResults(check_res, [msg])
    else:
        assertContainsCheckResults(check_res, [msg])


@pytest.mark.parametrize(('schema', 'value', 'message'), [
    (None, {'key': 'value'}, None),
    (None, '{"invalid": "json', 'Invalid JSON'),
    ({'type': 'unknown'}, {'key': 'value'}, 'Invalid JSON schema'),
    ({'type': 'object', 'properties': 'invalid'}, {'key': 'value'}, 'Invalid JSON schema'),
    ({'$ref': 'https://example.invalid/schema.json'}, {'key': 'value'}, 'Invalid JSON schema'),
    ({'type': 'object', 'properties': {'key': {'type': 'string'}}}, {'key': None}, 'Data does not match JSON schema'),
    ({'enum': ['a', 'b']}, '"a"', None),
    ({'enum': ['a', 'b']}, '"c"', 'Data does not match JSON schema'),
])
def test_check_json_field(schema, value, message):
    if isinstance(value, dict):
        value = json.dumps(value)

    p = create_project(project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        JsonField(id='field_json', schema=schema),
    ]))), findings_kwargs=[])
    f = create_finding(project=p, data={'field_json': value})

    check_res = p.perform_checks()
    msg = ErrorMessage(level=MessageLevel.WARNING, message=message, location=MessageLocationInfo(
                type=MessageLocationType.FINDING, id=f.finding_id, path='field_json'))
    if message:
        assertContainsCheckResults(check_res, [msg])
    else:
        assertNotContainsCheckResults(check_res, [msg])


@override_settings(JSONSCHEMA_VALIDATION_TIMEOUT=timedelta(milliseconds=0.000001))
def test_json_schema_timeout():
    project = create_project(project_type=create_project_type(finding_fields=serialize_field_definition(FINDING_FIELDS_CORE | FieldDefinition(fields=[
        JsonField(id='field_json', schema={'type': 'integer'}),
    ]))), findings_kwargs=[])
    finding = create_finding(project=project, data={'field_json': json.dumps(1)})
    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.ERROR, message='JSON schema timeout', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path='field_json')),
    ])


@pytest.mark.parametrize(('schema', 'value'), [
    ({'pattern': '^(a+)+$'}, 'a' * 40 + '!'),  # CPU time: regex backtracking
    ({'anyOf': [False] * 5000}, 'a' * 1_000_000),  # Memory: each error contains a copy of the value
])
def test_json_schema_dos(schema, value):
    start = time.monotonic()
    res = validate_json_schemas_in_subprocess([('1', {'type': 'integer'}), (json.dumps(value), schema)], timeout=1)
    assert [r.status for r in res] == ['ok', 'limit_exceeded']
    assert time.monotonic() - start < 3


@pytest.mark.parametrize(('username', 'expected'), [
    (None, True),
    ('', True),
    ('member', True),
    ('importedmember', True),
    ('notmember', False),
    ('nonexistent', False),
])
def test_check_user_field_member(username, expected):
    users = {
        'member': create_user(),
        'notmember': create_user(),
        'importedmember': {'id': str(uuid4()), 'name': 'Imported Member'},
        'nonexistent': {'id': str(uuid4())},
    }
    p = create_project(members=[users['member']], imported_members=[users['importedmember']], findings_kwargs=[])
    f = create_finding(project=p, data={'field_user': str(get_key_or_attr(users.get(username), 'id')) if username in users else username})
    check_res = p.perform_checks()
    msg = ErrorMessage(level=MessageLevel.WARNING, message='Invalid user ID', location=MessageLocationInfo(
        type=MessageLocationType.FINDING, id=f.finding_id, path='field_user'))
    if expected:
        assertNotContainsCheckResults(check_res, [msg])
    else:
        assertContainsCheckResults(check_res, [msg])


def test_comments():
    user = create_user()
    project = create_project(members=[user], findings_kwargs=[])
    finding = create_finding(project=project)
    section = project.sections.get(section_id='other')
    comment_open1 = create_comment(finding=finding, path='data.field_markdown', status=CommentStatus.OPEN, user=user)
    comment_open2 = create_comment(section=section, path='data.field_enum', status=CommentStatus.OPEN, user=user)
    comment_resolved1 = create_comment(finding=finding, path='data.field_cvss', status=CommentStatus.RESOLVED, user=user)
    comment_resolved2 = create_comment(section=section, path='data.field_string', status=CommentStatus.RESOLVED, user=user)

    assertContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved comment', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path=comment_open1.path.removeprefix('data.'))),
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved comment', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id=section.section_id, path=comment_open2.path.removeprefix('data.'))),
    ])
    assertNotContainsCheckResults(project.perform_checks(), [
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved comment', location=MessageLocationInfo(
            type=MessageLocationType.FINDING, id=finding.finding_id, path=comment_resolved1.path.removeprefix('data.'))),
        ErrorMessage(level=MessageLevel.WARNING, message='Unresolved comment', location=MessageLocationInfo(
            type=MessageLocationType.SECTION, id=section.section_id, path=comment_resolved2.path.removeprefix('data.'))),
    ])
