import json

from django.core.validators import RegexValidator
from rest_framework import serializers

validate_jira_project_id_or_key = RegexValidator(
    regex=r'\A[A-Za-z0-9_]+\Z',
    message='Invalid Jira project ID or key.',
)


def quote_jql_string(value: str) -> str:
    return json.dumps(value)


class JiraIssueSerializer(serializers.Serializer):
    finding = serializers.UUIDField()
    summary = serializers.CharField()
    description = serializers.DictField()

    def validate_finding(self, value):
        finding = next((f for f in self.context['project'].findings.all() if f.finding_id == value), None)
        if not finding:
            raise serializers.ValidationError(f'Finding with ID {value} does not exist in the project.')
        return finding


class JiraProjectSerializer(serializers.Serializer):
    id = serializers.CharField()
    key = serializers.CharField()
    name = serializers.CharField()


class JiraProjectsResponseSerializer(serializers.Serializer):
    projects = JiraProjectSerializer(many=True)


class JiraIssueTypeSerializer(serializers.Serializer):
    id = serializers.CharField()
    name = serializers.CharField()


class JiraIssueTypesResponseSerializer(serializers.Serializer):
    issueTypes = JiraIssueTypeSerializer(many=True)


class JiraExportSerializer(serializers.Serializer):
    jira_project = serializers.CharField(validators=[validate_jira_project_id_or_key])
    issue_type = serializers.CharField(validators=[validate_jira_project_id_or_key])
    issues = JiraIssueSerializer(many=True)
    extra_fields = serializers.DictField(required=False, default=dict)


class JiraFieldOptionSerializer(serializers.Serializer):
    value = serializers.CharField()
    title = serializers.CharField()


class JiraCreateFieldSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()
    required = serializers.BooleanField()
    control = serializers.ChoiceField(choices=['user', 'multiuser', 'select', 'multiselect', 'cascading', 'date', 'datetime', 'labels', 'team', 'text', 'textarea', 'number'])
    auto = serializers.ChoiceField(choices=['start_date', 'due_date', 'priority'], allow_null=True)
    schema_type = serializers.CharField(allow_null=True)
    options = JiraFieldOptionSerializer(many=True, required=False)


class JiraUnsupportedFieldSerializer(serializers.Serializer):
    key = serializers.CharField()
    name = serializers.CharField()


class JiraCreateFieldsResponseSerializer(serializers.Serializer):
    fields = JiraCreateFieldSerializer(many=True)
    unsupported_required = JiraUnsupportedFieldSerializer(many=True)


class JiraFindingDefaultsSerializer(serializers.Serializer):
    finding = serializers.UUIDField()
    severity = serializers.CharField(allow_null=True)
    priority = serializers.CharField(allow_null=True)
    sla_days = serializers.IntegerField(allow_null=True)
    start_date = serializers.DateField()
    due_date = serializers.DateField(allow_null=True)


class JiraSettingsResponseSerializer(serializers.Serializer):
    selection_mode = serializers.ChoiceField(choices=['default', 'locked', 'manual'])
    default_project = serializers.CharField(allow_blank=True)
    default_issue_type = serializers.CharField(allow_blank=True)
    default_target = serializers.DictField(allow_null=True)
    sla_day_mode = serializers.CharField()
    findings = JiraFindingDefaultsSerializer(many=True)



class JiraConfigurationTestSerializer(serializers.Serializer):
    values = serializers.DictField(required=False, default=dict)


class JiraConfigurationChoicesSerializer(serializers.Serializer):
    field = serializers.ChoiceField(choices=[
        'JIRA_DEFAULT_PROJECT', 'JIRA_DEFAULT_ISSUE_TYPE', 'JIRA_START_DATE_FIELD',
        'JIRA_PRIORITY_CRITICAL', 'JIRA_PRIORITY_HIGH', 'JIRA_PRIORITY_MEDIUM', 'JIRA_PRIORITY_LOW', 'JIRA_PRIORITY_INFO',
    ])
    values = serializers.DictField(required=False, default=dict)
