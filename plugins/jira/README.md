# Jira Plugin

Export findings from SysReptor to Atlassian Jira as issues. This plugin creates and updates Jira issues directly from your security assessment findings, enabling seamless integration with issue tracking workflows.

Features:
- **Export Findings to Jira**: Convert SysReptor findings into Jira issues
- **Finding Selection**: Choose specific findings to export
- **Project Selection**: Choose which Jira project to export findings to
- **Issue Type Selection**: Select the appropriate issue type (Bug, Task, etc.)
- **Smart Updates**: Automatically detects existing issues and updates them instead of creating duplicates
- **Inline Images**: Referenced images are uploaded as Jira attachments and embedded inline in the issue description at the position where they appear in the finding (Jira Cloud)
- **Issue Fields**: Fill in the fields of the selected issue type (assignee, labels, team, components, custom select/text/date fields, ...). Required fields are validated before exporting.
- **Default Project and Issue Type**: Preselect a default project and issue type, lock exports to them, or select them manually on every export
- **Priority Mapping**: Set the Jira priority of new issues based on the finding severity (e.g. Critical → "Critical Vulnerability")
- **SLA Due Dates**: Set the start date to the export date and the due date to start date + SLA days of the finding severity (business or calendar days)


## Installation
Add `jira` to the `ENABLED_PLUGINS` variable in your `app.env` and restart your containers using `docker compose up -d` from the `deploy` directory.

```shell
ENABLED_PLUGINS="jira"
```

## Configuration
After enabling the plugin, configure your Jira connection in the SysReptor settings.

Jira REST API version 3 is required. The Jira Cloud platform REST API is supported.

1. **Jira URL**: Base URL of your Jira instance (e.g., `https://your-company.atlassian.net`)
2. **Jira Username**: Username for authentication (usually your email for Jira Cloud)
3. **Jira API Token**: API token for authentication

Then click **Test Connection** in **Settings → Plugin jira**. After a successful test, the following settings are shown and their values can be selected from your Jira instance:

4. **Default Jira Project** (`JIRA_DEFAULT_PROJECT`) and **Default Jira Issue Type** (`JIRA_DEFAULT_ISSUE_TYPE`)
5. **Project and Issue Type Selection** (`JIRA_SELECTION_MODE`):
   - `default`: preselect the defaults, users can change them
   - `locked`: always export to the defaults (enforced by the API)
   - `manual`: select project and issue type on every export
6. **Jira Priority per Severity** (`JIRA_PRIORITY_CRITICAL`, `JIRA_PRIORITY_HIGH`, `JIRA_PRIORITY_MEDIUM`, `JIRA_PRIORITY_LOW`, `JIRA_PRIORITY_INFO`): priorities available for the default project and issue type (e.g. Critical → `Critical Vulnerability`)
7. **Jira Start Date Field** (`JIRA_START_DATE_FIELD`): date field set to the export date (default: auto-detect a field called "Start date")

Always available:

8. **SLA in Days per Severity** (`JIRA_SLA_DAYS`) and **SLA Day Counting** (`JIRA_SLA_DAY_MODE`): business days (skip Saturday and Sunday) or calendar days

The export page shows a warning if the default project, default issue type or a mapped priority does not exist in Jira.

Priority, start date and due date are only set if the fields are on the create screen of the issue type.
Values entered in the export page take precedence over the automatic values.
When findings are exported again, existing issues only get summary and description updated; fields changed in Jira (due date, priority, assignee, ...) are not overwritten.


![Jira Export in SysReptor](docs/jiraexport.png)

