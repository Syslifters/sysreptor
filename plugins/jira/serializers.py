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
    issue_type = serializers.CharField()
    issues = JiraIssueSerializer(many=True)
