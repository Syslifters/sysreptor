from sysreptor.plugins import (
    EnumChoice,
    EnumField,
    FieldDefinition,
    NumberField,
    ObjectField,
    PluginConfig,
    StringField,
)

SEVERITY_LABELS = [
    ('critical', 'Critical'),
    ('high', 'High'),
    ('medium', 'Medium'),
    ('low', 'Low'),
    ('info', 'Info'),
]


class JiraExportPluginConfig(PluginConfig):
    """
    Export findings to Atlassian Jira.
    Creates Jira issues from SysReptor findings.
    """

    plugin_id = '2cb192a0-8591-4de6-aaea-656b44370a23'
    professional_only = True

    # Fields with extra_info "requires_connection_test" are shown in the settings page after testing the connection.
    # Fields with "choices_source" are selected from values loaded from Jira.
    configuration_helper_url = 'configuration/'

    configuration_definition = FieldDefinition(fields=[
        StringField(
            id='JIRA_URL',
            label='Jira URL',
            required=False,
            pattern='^https?://.*$',
            help_text='Base URL of your Jira instance (e.g., https://your-company.atlassian.net)'),
        StringField(
            id='JIRA_USERNAME',
            label='Jira Username',
            required=False,
            help_text='Jira username for authentication (usually your email for Cloud)'),
        StringField(
            id='JIRA_API_TOKEN',
            label='Jira API Token',
            required=False,
            help_text='API token for authentication. Test the connection to configure the Jira defaults below.',
            extra_info={'secret': True}),
        StringField(
            id='JIRA_DEFAULT_PROJECT',
            label='Default Jira Project',
            required=False,
            help_text='Jira project (space) that is preselected for exports.',
            extra_info={'requires_connection_test': True, 'choices_source': True}),
        StringField(
            id='JIRA_DEFAULT_ISSUE_TYPE',
            label='Default Jira Issue Type',
            required=False,
            help_text='Issue type that is preselected for exports.',
            extra_info={'requires_connection_test': True, 'choices_source': True, 'choices_depends_on': ['JIRA_DEFAULT_PROJECT']}),
        EnumField(
            id='JIRA_SELECTION_MODE',
            label='Project and Issue Type Selection',
            required=False,
            default='default',
            choices=[
                EnumChoice(value='default', label='Preselect defaults, allow changing them'),
                EnumChoice(value='locked', label='Always use defaults (cannot be changed during export)'),
                EnumChoice(value='manual', label='Select manually on every export'),
            ],
            help_text='How the Jira project and issue type are selected in the export page.',
            extra_info={'requires_connection_test': True}),
        *[
            StringField(
                id=f'JIRA_PRIORITY_{level.upper()}',
                label=f'Jira Priority for {label} Findings',
                required=False,
                help_text=f'Jira priority of new issues for {label.lower()} findings. Empty: Jira default priority.',
                extra_info={'requires_connection_test': True, 'choices_source': True, 'choices_depends_on': ['JIRA_DEFAULT_PROJECT', 'JIRA_DEFAULT_ISSUE_TYPE']})
            for level, label in SEVERITY_LABELS
        ],
        ObjectField(
            id='JIRA_SLA_DAYS',
            label='SLA in Days per Severity',
            help_text='Due date of new Jira issues = start date + SLA days of the finding severity. '
                      'Empty values do not set a due date.',
            properties=[
                NumberField(id=level, label=label, required=False, minimum=0, maximum=3650)
                for level, label in SEVERITY_LABELS
            ]),
        EnumField(
            id='JIRA_SLA_DAY_MODE',
            label='SLA Day Counting',
            required=False,
            default='business_days',
            choices=[
                EnumChoice(value='business_days', label='Business days (skip Saturday and Sunday)'),
                EnumChoice(value='calendar_days', label='Calendar days'),
            ]),
        StringField(
            id='JIRA_START_DATE_FIELD',
            label='Jira Start Date Field',
            required=False,
            help_text='Date field that is set to the export date. Empty: auto-detect a field called "Start date".',
            extra_info={'requires_connection_test': True, 'choices_source': True, 'choices_depends_on': ['JIRA_DEFAULT_PROJECT', 'JIRA_DEFAULT_ISSUE_TYPE']}),
    ])
