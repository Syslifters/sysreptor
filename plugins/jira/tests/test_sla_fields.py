import datetime

import pytest

from ..fields import Control, find_start_date_field, parse_create_fields, resolve_priority_id, to_jira_value
from ..sla import SlaDayMode, add_sla_days, get_sla_days, normalize_severity

THU = datetime.date(2026, 12, 17)
FRI = datetime.date(2026, 12, 18)
SAT = datetime.date(2026, 12, 19)


@pytest.mark.parametrize(('start', 'days', 'mode', 'expected'), [
    (THU, 5, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 24)),
    (FRI, 1, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 21)),
    (FRI, 5, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 25)),
    (SAT, 1, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 21)),
    (SAT, 0, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 21)),
    (THU, 0, SlaDayMode.BUSINESS_DAYS, THU),
    (THU, 10, SlaDayMode.BUSINESS_DAYS, datetime.date(2026, 12, 31)),
    (THU, 5, SlaDayMode.CALENDAR_DAYS, datetime.date(2026, 12, 22)),
    (SAT, 0, SlaDayMode.CALENDAR_DAYS, SAT),
])
def test_add_sla_days(start, days, mode, expected):
    assert add_sla_days(start, days, mode) == expected


@pytest.mark.parametrize(('level', 'expected'), [
    ('critical', 'critical'), ('High', 'high'), ('informational', 'info'), ('none', 'info'), (None, None), ('weird', None),
])
def test_normalize_severity(level, expected):
    assert normalize_severity(level) == expected


def test_get_sla_days():
    config = {'critical': 5, 'high': None, 'medium': 'x', 'low': -1, 'info': 0}
    assert get_sla_days(config, 'critical') == 5
    assert get_sla_days(config, 'high') is None
    assert get_sla_days(config, 'medium') is None
    assert get_sla_days(config, 'low') is None
    assert get_sla_days(config, 'info') == 0
    assert get_sla_days(config, None) is None
    assert get_sla_days(None, 'critical') is None


DATE_FIELDS = [
    {'fieldId': 'duedate', 'name': 'Due date', 'schema': {'type': 'date', 'system': 'duedate'}},
    {'fieldId': 'customfield_1', 'name': 'Start date', 'schema': {'type': 'date'}},
    {'fieldId': 'customfield_2', 'name': 'Go-Live', 'schema': {'type': 'date'}},
]


def test_find_start_date_field():
    assert find_start_date_field(DATE_FIELDS) == 'customfield_1'
    assert find_start_date_field(DATE_FIELDS, configured='go-live') == 'customfield_2'
    assert find_start_date_field(DATE_FIELDS, configured='customfield_2') == 'customfield_2'
    assert find_start_date_field(DATE_FIELDS, configured='duedate') is None
    assert find_start_date_field(DATE_FIELDS[2:]) is None


def test_parse_priority_and_resolve():
    fields = parse_create_fields([
        {'fieldId': 'priority', 'name': 'Priority', 'schema': {'type': 'priority'}, 'allowedValues': [
            {'id': '1', 'name': 'Critical Vulnerability'}, {'id': '2', 'name': 'Low'},
        ]},
    ])
    assert resolve_priority_id(fields, 'critical vulnerability') == '1'
    assert resolve_priority_id(fields, 'Unknown') is None
    assert resolve_priority_id(fields, None) is None


@pytest.mark.parametrize(('control', 'value', 'expected'), [
    (Control.USER, 'acc', {'accountId': 'acc'}),
    (Control.DATE, '2026-12-17', '2026-12-17'),
    (Control.DATE, datetime.date(2026, 12, 17), '2026-12-17'),
    (Control.LABELS, ['a', '', 'b'], ['a', 'b']),
    (Control.TEAM, {'id': 't1', 'name': 'x'}, 't1'),
    (Control.NUMBER, '3', 3.0),
    (Control.TEXT, 'abc', 'abc'),
    (Control.USER, None, None),
    (Control.LABELS, [], None),
])
def test_to_jira_value(control, value, expected):
    assert to_jira_value({'name': 'f', 'control': control}, value) == expected


def test_to_jira_value_select_validation():
    field = {'name': 'f', 'control': Control.MULTISELECT, 'options': [{'value': '1', 'title': 'A'}]}
    assert to_jira_value(field, ['1']) == [{'id': '1'}]
    with pytest.raises(ValueError, match='Invalid value'):
        to_jira_value(field, ['2'])
