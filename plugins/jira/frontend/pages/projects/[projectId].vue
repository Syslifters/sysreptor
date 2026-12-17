<template>
  <v-container fluid class="pa-4">
    <v-row>
      <v-col cols="12" class="d-flex align-start">
        <div class="flex-grow-1">
          <h1 class="text-headline-large font-weight-bold ma-0">Export to Jira</h1>
          <p class="text-body-large mt-2">
            Export selected findings from {{ project.name }} to Jira as issues.
          </p>
        </div>
        <s-btn-secondary
          v-if="auth.user.value?.is_admin"
          :href="settingsPageUrl"
          target="_top"
          prepend-icon="mdi-cog"
          text="Jira Settings"
        />
      </v-col>
    </v-row>

    <v-row v-if="settingsWarnings.length > 0">
      <v-col cols="12">
        <v-alert type="warning" density="compact">
          <div v-for="w in settingsWarnings" :key="w">{{ w }}</div>
          <div v-if="auth.user.value?.is_admin" class="mt-1">
            Check the Jira plugin configuration in <a :href="settingsPageUrl" target="_top">Settings</a>.
          </div>
        </v-alert>
      </v-col>
    </v-row>

    <v-row>
      <v-col cols="12" md="6">
        <s-autocomplete
          v-model="selectedJiraProject"
          label="Jira Project"
          :items="jiraProjects"
          item-title="name"
          item-value="id"
          :item-props="(project: JiraProject) => ({ subtitle: project.key })"
          :loading="loadingProjects"
          :disabled="!canUseJira || loadingProjects || isLocked"
          @update:model-value="() => onJiraProjectChange()"
          :hint="isLocked ? 'Fixed by the Jira plugin settings' : 'Select the Jira project to export findings to'"
          persistent-hint
          spellcheck="off"
        />
      </v-col>

      <v-col cols="12" md="6">
        <s-select
          v-model="selectedIssueType"
          label="Issue Type"
          :items="issueTypes"
          item-title="name"
          item-value="id"
          :loading="loadingIssueTypes"
          :disabled="!canUseJira || !selectedJiraProject || loadingIssueTypes || (isLocked && !!lockedIssueTypeId)"
          @update:model-value="onIssueTypeChange"
          :hint="isLocked && lockedIssueTypeId ? 'Fixed by the Jira plugin settings' : 'Select the type of issue to create (e.g., Bug, Task)'"
          persistent-hint
        />
      </v-col>
    </v-row>

    <v-row v-if="selectedProjectInfo && selectedIssueTypeInfo">
      <v-col cols="12">
        <v-alert type="info" variant="tonal" density="compact" icon="mdi-jira">
          New issues will be created in <strong>{{ selectedProjectInfo.name }} ({{ selectedProjectInfo.key }})</strong>
          as <strong>{{ selectedIssueTypeInfo.name }}</strong>.
          <span v-if="jiraFields.length > 0">Fill in the issue fields below.</span>
        </v-alert>
      </v-col>
    </v-row>

    <v-row v-if="loadingFields || jiraFields.length > 0 || unsupportedRequiredFields.length > 0" class="mt-2">
      <v-col cols="12">
        <v-card>
          <v-card-title>Issue Fields</v-card-title>
          <v-card-subtitle>
            Values are applied to every new issue. Fields marked "auto" are set per finding unless you enter a value.
          </v-card-subtitle>
          <v-card-text>
            <v-alert v-if="unsupportedRequiredFields.length > 0" type="warning" density="compact" class="mb-2">
              The issue type has required fields that cannot be set from SysReptor:
              <strong>{{ unsupportedRequiredFields.map(f => f.name).join(', ') }}</strong>.
              Jira will reject new issues unless these fields get a default value in Jira (field configuration)
              or are made optional.
            </v-alert>
            <v-progress-linear v-if="loadingFields" indeterminate class="mb-2" />
            <v-row v-else dense>
              <v-col
                v-for="field in jiraFields"
                :key="field.key"
                cols="12"
                md="6"
              >
                <v-autocomplete
                  v-if="field.control === 'user' || field.control === 'multiuser'"
                  v-model="fieldValues[field.key]"
                  :multiple="field.control === 'multiuser'"
                  :chips="field.control === 'multiuser'"
                  :closable-chips="field.control === 'multiuser'"
                  :label="fieldLabel(field)"
                  :items="userItems[field.key] || []"
                  item-title="displayName"
                  item-value="accountId"
                  :loading="userLoading[field.key]"
                  :no-filter="true"
                  clearable
                  hide-details="auto"
                  density="comfortable"
                  variant="outlined"
                  :error-messages="fieldError(field)"
                  @update:search="(q: string) => onUserSearch(field.key, q)"
                />
                <s-select
                  v-else-if="field.control === 'select' || field.control === 'cascading'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  :items="field.options || []"
                  item-title="title"
                  item-value="value"
                  clearable
                  :placeholder="field.auto ? autoHint(field) : undefined"
                  :persistent-placeholder="!!field.auto"
                  :hint="field.auto ? autoHint(field) : undefined"
                  :persistent-hint="!!field.auto"
                  :error-messages="fieldError(field)"
                />
                <s-select
                  v-else-if="field.control === 'multiselect'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  :items="field.options || []"
                  item-title="title"
                  item-value="value"
                  multiple
                  chips
                  closable-chips
                  clearable
                  :error-messages="fieldError(field)"
                />
                <v-text-field
                  v-else-if="field.control === 'date'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  type="date"
                  clearable
                  density="comfortable"
                  variant="outlined"
                  :hint="field.auto ? autoHint(field) : undefined"
                  :persistent-hint="!!field.auto"
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
                <v-combobox
                  v-else-if="field.control === 'labels'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  multiple
                  chips
                  closable-chips
                  clearable
                  density="comfortable"
                  variant="outlined"
                  hint="Type a value and press Enter. Labels cannot contain spaces."
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
                <v-autocomplete
                  v-else-if="field.control === 'team'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  :items="teamItems[field.key] || []"
                  item-title="name"
                  item-value="id"
                  :loading="teamLoading[field.key]"
                  clearable
                  density="comfortable"
                  variant="outlined"
                  hint="Teams used in recent issues of this project"
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
                <v-text-field
                  v-else-if="field.control === 'datetime'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  type="datetime-local"
                  clearable
                  density="comfortable"
                  variant="outlined"
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
                <v-textarea
                  v-else-if="field.control === 'textarea'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  rows="2"
                  auto-grow
                  clearable
                  density="comfortable"
                  variant="outlined"
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
                <v-text-field
                  v-else-if="field.control === 'text' || field.control === 'number'"
                  v-model="fieldValues[field.key]"
                  :label="fieldLabel(field)"
                  :type="field.control === 'number' ? 'number' : 'text'"
                  clearable
                  density="comfortable"
                  variant="outlined"
                  hide-details="auto"
                  :error-messages="fieldError(field)"
                />
              </v-col>
            </v-row>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-row class="mt-4">
      <v-col cols="12">
        <v-card>
          <v-card-title class="d-flex align-center ga-2">
            <v-badge
              :content="selectedFindings.length"
              :model-value="selectedFindings.length > 0"
              floating
              location="top left"
              :offset-x="8"
              :offset-y="16"
            >
              <s-checkbox
                :model-value="allFindingsSelected"
                @update:model-value="$event ? selectAllFindings() : clearFindingSelection()"
                :indeterminate="someFindingsSelected && !allFindingsSelected"
                :disabled="!canUseJira || findings.length === 0"
                density="comfortable"
                class="select-all-checkbox"
              />
              <v-tooltip activator="parent" location="top">
                <span v-if="selectedFindings.length === 0">Select all</span>
                <span v-else>{{ selectedFindings.length }} selected</span>
              </v-tooltip>
            </v-badge>
            Select Findings to Export
          </v-card-title>
          <v-card-text>
            <v-list
              v-model:selected="selectedFindings"
              select-strategy="leaf"
              density="compact"
              class="finding-list"
            >
              <v-list-item
                v-for="finding in findings"
                :key="finding.id"
                :value="finding"
                :class="`finding-level-${riskLevel(finding)}`"
              >
                <template #prepend="{ isSelected, select }">
                  <v-list-item-action start>
                    <v-checkbox-btn
                      :model-value="isSelected"
                      @update:model-value="select"
                      density="compact"
                    />
                  </v-list-item-action>
                </template>
                <template #default>
                  <v-list-item-title class="text-body-medium">
                    {{ finding.data.title || 'Untitled Finding' }}
                  </v-list-item-title>
                </template>
                <template #append>
                  <template v-if="findingDefaults[finding.id]">
                    <v-chip
                      v-if="hasAutoField('priority') && !fieldValues['priority'] && findingDefaults[finding.id]!.priority"
                      size="small"
                      variant="tonal"
                      :color="isKnownPriority(findingDefaults[finding.id]!.priority) ? undefined : 'warning'"
                      :prepend-icon="isKnownPriority(findingDefaults[finding.id]!.priority) ? 'mdi-flag' : 'mdi-flag-off'"
                      class="ml-1"
                    >
                      {{ findingDefaults[finding.id]!.priority }}
                      <v-tooltip v-if="!isKnownPriority(findingDefaults[finding.id]!.priority)" activator="parent" location="top">
                        Priority not found in Jira. The Jira default priority is used.
                      </v-tooltip>
                    </v-chip>
                    <v-chip
                      v-if="hasAutoField('due_date') && !fieldValues[autoFieldKey('due_date')!] && findingDefaults[finding.id]!.due_date"
                      size="small"
                      variant="tonal"
                      prepend-icon="mdi-calendar-clock"
                      class="ml-1"
                    >
                      Due {{ findingDefaults[finding.id]!.due_date }}
                      <v-tooltip activator="parent" location="top">
                        SLA {{ findingDefaults[finding.id]!.sla_days }} {{ jiraSettings?.sla_day_mode === 'calendar_days' ? 'calendar' : 'business' }} day(s) for {{ findingDefaults[finding.id]!.severity }} findings
                      </v-tooltip>
                    </v-chip>
                  </template>
                </template>
              </v-list-item>
              <v-list-item v-if="findings.length === 0">
                <v-list-item-title>No findings in this project</v-list-item-title>
              </v-list-item>
            </v-list>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-row class="mt-4">
      <v-col cols="12">
        <permission-info :permission="UserPermission.PROJECT_EXPORT">
          <s-btn-primary
            @click="exportToJira"
            :loading="exporting"
            :disabled="!canExport"
            prepend-icon="mdi-export"
            text="Export to Jira"
          >
            <template #loader>
              <s-saving-loader-spinner />
              Exporting...
            </template>
          </s-btn-primary>
        </permission-info>
        <span v-if="selectedFindings.length > 0" class="ml-4 text-body-medium">
          {{ selectedFindings.length }} finding(s) selected
        </span>
        <span v-if="missingRequiredFields.length > 0" class="ml-4 text-body-medium text-error">
          Required: {{ missingRequiredFields.map(f => f.name).join(', ') }}
        </span>
      </v-col>
    </v-row>

    <!-- Export Results Dialog -->
    <s-dialog v-model="showResultsDialog" max-width="800">
      <template #title>Export Results</template>
      <template #default>
        <v-card-text>
          <v-alert
            v-if="successfulIssues.length > 0"
            type="success"
            class="mb-4"
          >
            Successfully processed {{ successfulIssues.length }} issue(s)
          </v-alert>

          <v-alert
            v-if="exportResults.failed.length > 0"
            type="error"
            class="mb-4"
          >
            Failed to process {{ exportResults.failed.length }} issue(s)
          </v-alert>

          <div v-if="successfulIssues.length > 0">
            <h3 class="text-title-medium mt-0 mb-2">Jira Issues:</h3>
            <v-list density="compact">
              <v-list-item
                v-for="issue in successfulIssues"
                :key="issue.jira_key"
                :title="getFindingTitle(issue.finding)"
                :subtitle="issue.jira_key"
                :href="sanitizeUrl(issue.jira_url)"
                target="_blank"
                prepend-icon="mdi-open-in-new"
              >
                <template #append>
                  <v-chip
                    size="small"
                    :color="getStatusColor(issue.status)"
                    variant="flat"
                  >
                    {{ issue.status }}
                  </v-chip>
                </template>
              </v-list-item>
            </v-list>
          </div>

          <div v-if="exportResults.failed.length > 0" class="mt-4">
            <h3 class="text-title-medium mt-0 mb-2">Failed Issues:</h3>
            <v-list density="compact">
              <v-list-item
                v-for="issue in exportResults.failed"
                :key="issue.finding"
                :title="getFindingTitle(issue.finding)"
              >
                <v-list-item-subtitle class="text-error">
                  {{ issue.error }}
                </v-list-item-subtitle>
              </v-list-item>
            </v-list>
          </div>
        </v-card-text>
      </template>
    </s-dialog>
  </v-container>
</template>

<script setup lang="ts">
import {
  useFetchE,
  type PentestProject,
  type PentestFinding,
  type ProjectType,
} from '#imports';
import { getFindingRiskLevel, sortFindings } from '@base/utils/project';
import { sanitizeUrl } from '@base/utils/urls';
import { findingToADF } from '@/utils/finding2adf';

type JiraProject = {
  id: string;
  key: string;
  name: string;
}

type JiraIssueType = {
  id: string;
  name: string;
}

type JiraFieldOption = {
  value: string;
  title: string;
}

type JiraField = {
  key: string;
  name: string;
  required: boolean;
  control: 'user' | 'multiuser' | 'select' | 'multiselect' | 'cascading' | 'date' | 'datetime' | 'labels' | 'team' | 'text' | 'textarea' | 'number';
  auto: 'start_date' | 'due_date' | 'priority' | null;
  options?: JiraFieldOption[];
}

type JiraUser = {
  accountId: string;
  displayName: string;
}

type JiraTeam = {
  id: string;
  name: string;
}

type JiraFindingDefaults = {
  finding: string;
  severity: string | null;
  priority: string | null;
  sla_days: number | null;
  start_date: string;
  due_date: string | null;
}

type JiraSettings = {
  selection_mode: 'default' | 'locked' | 'manual';
  default_project: string;
  default_issue_type: string;
  default_target: null | {
    error?: string;
    project?: { id: string; key: string; name: string };
    issue_type?: JiraIssueType | null;
  };
  sla_day_mode: 'business_days' | 'calendar_days';
  findings: JiraFindingDefaults[];
}

type JiraExportResult = {
  finding: string;
  jira_key: string;
  jira_url: string;
}

interface ExportResults {
  created: JiraExportResult[];
  updated: JiraExportResult[];
  unchanged: JiraExportResult[] ;
  failed: { finding: string; error: string }[];
}

const route = useRoute();
const appConfig = useAppConfig();
const auth = useAuth();

// Load project data
const project = await useFetchE<PentestProject & { findings: PentestFinding[] }>(
  `/api/v1/pentestprojects/${route.params.projectId}/`,
  { method: 'GET' }
);
const projectType = await useFetchE<ProjectType>(
  `/api/v1/projecttypes/${project.value.project_type}/`,
  { method: 'GET' }
);
useAsyncDataE(async () => await auth.fetchUser());

const findings = computed(() =>
  sortFindings({
    findings: project.value.findings,
    projectType: projectType.value,
    overrideFindingOrder: project.value.override_finding_order,
  })
);

// Jira data
const jiraProjects = ref<JiraProject[]>([]);
const issueTypes = ref<JiraIssueType[]>([]);
const selectedJiraProject = ref<string>('');
const selectedIssueType = ref<string>('');
const selectedFindings = ref<PentestFinding[]>([...findings.value]);

// Plugin settings: defaults, selection mode and automatic values per finding
const jiraSettings = ref<JiraSettings | null>(null);
const findingDefaults = computed(() => Object.fromEntries((jiraSettings.value?.findings || []).map(f => [f.finding, f])) as Record<string, JiraFindingDefaults>);
const isLocked = computed(() => jiraSettings.value?.selection_mode === 'locked' && !!jiraSettings.value?.default_target?.project);
const lockedIssueTypeId = computed(() => isLocked.value ? jiraSettings.value?.default_target?.issue_type?.id : undefined);
const settingsPageUrl = '/settings/';

// Dynamic issue fields (depend on selected project + issue type)
const jiraFields = ref<JiraField[]>([]);
const unsupportedRequiredFields = ref<{ key: string; name: string }[]>([]);
const fieldValues = ref<Record<string, any>>({});
const loadingFields = ref(false);
const userItems = ref<Record<string, JiraUser[]>>({});
const userLoading = ref<Record<string, boolean>>({});
const userSearchTimers: Record<string, ReturnType<typeof setTimeout>> = {};
const teamItems = ref<Record<string, JiraTeam[]>>({});
const teamLoading = ref<Record<string, boolean>>({});
let fieldsRequestId = 0;

const selectedProjectInfo = computed(() => jiraProjects.value.find(p => p.id === selectedJiraProject.value));
const selectedIssueTypeInfo = computed(() => issueTypes.value.find(t => t.id === selectedIssueType.value));

// UI state
const loadingProjects = ref(false);
const loadingIssueTypes = ref(false);
const exporting = ref(false);
const showResultsDialog = ref(false);
const exportResults = ref<ExportResults>({
  created: [],
  updated: [],
  unchanged: [],
  failed: [],
});

const allFindingsSelected = computed(() =>
  findings.value.length > 0 && selectedFindings.value.length === findings.value.length
);
const someFindingsSelected = computed(() => selectedFindings.value.length > 0);

const canUseJira = computed(() => auth.hasPermission(UserPermission.PROJECT_EXPORT));
function isEmptyValue(value: any) {
  return value === null || value === undefined || value === '' || (Array.isArray(value) && value.length === 0);
}
const missingRequiredFields = computed(() => jiraFields.value.filter(f => f.required && !f.auto && isEmptyValue(fieldValues.value[f.key])));
const canExport = computed(() =>
  canUseJira.value &&
  selectedJiraProject.value &&
  selectedIssueType.value &&
  selectedFindings.value.length > 0 &&
  missingRequiredFields.value.length === 0 &&
  !loadingFields.value &&
  !exporting.value
);

function fieldLabel(field: JiraField) {
  return field.name + (field.required && !field.auto ? ' *' : '') + (field.auto ? ' (auto)' : '');
}
function fieldError(field: JiraField) {
  return (field.required && !field.auto && isEmptyValue(fieldValues.value[field.key])) ? ['Required'] : [];
}
function autoHint(field: JiraField) {
  switch (field.auto) {
    case 'start_date': return 'Automatic: export date (today)';
    case 'due_date': return 'Automatic: start date + SLA days of the finding severity';
    case 'priority': return 'Automatic: priority mapped from the finding severity';
    default: return undefined;
  }
}
function autoFieldKey(auto: JiraField['auto']) {
  return jiraFields.value.find(f => f.auto === auto)?.key;
}
function hasAutoField(auto: JiraField['auto']) {
  return !!autoFieldKey(auto);
}
function isKnownPriority(name: string | null) {
  const options = jiraFields.value.find(f => f.key === 'priority')?.options || [];
  return !!name && options.some(o => o.title.trim().toLowerCase() === name.trim().toLowerCase());
}
const settingsWarnings = computed(() => {
  const warnings: string[] = [];
  const s = jiraSettings.value;
  if (!s) {
    return warnings;
  }
  if (s.default_target?.error) {
    warnings.push(s.default_target.error);
  } else if (s.default_target?.project && s.default_issue_type && !s.default_target.issue_type) {
    warnings.push(`Default issue type "${s.default_issue_type}" does not exist in Jira project "${s.default_target.project.key}".`);
  }
  if (hasAutoField('priority') && !fieldValues.value['priority']) {
    const unknown = [...new Set(selectedFindings.value
      .map(f => findingDefaults.value[f.id]?.priority)
      .filter((p): p is string => !!p && !isKnownPriority(p)))];
    if (unknown.length > 0) {
      warnings.push(`Priorities not found in Jira (Jira default priority is used): ${unknown.join(', ')}`);
    }
  }
  return warnings;
});

function selectAllFindings() {
  selectedFindings.value = [...findings.value];
}

function clearFindingSelection() {
  selectedFindings.value = [];
}

// Load Jira projects on mount
onMounted(async () => {
  if (!auth.user.value) {
    await auth.fetchUser();
  }
  if (!canUseJira.value) {
    return;
  }
  await Promise.all([loadJiraSettings(), loadJiraProjects()]);
  await applyInitialSelection();
});

async function loadJiraSettings() {
  try {
    jiraSettings.value = await $fetch<JiraSettings>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/settings/`,
      { method: 'GET' }
    );
  } catch (error: any) {
    errorToast(`Failed to load Jira settings: ${error.message || error}`);
  }
}

async function loadJiraProjects() {
  loadingProjects.value = true;
  try {
    const response = await $fetch<{ projects: JiraProject[] }>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/projects/`,
      { method: 'GET' }
    );
    jiraProjects.value = response.projects
      .slice()
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: 'base' }));
  } catch (error: any) {
    errorToast(`Failed to load Jira projects: ${error.message || error}`);
  } finally {
    loadingProjects.value = false;
  }
}

async function applyInitialSelection() {
  const mode = jiraSettings.value?.selection_mode || 'default';
  if (mode === 'manual') {
    // Always select the project and issue type manually
    return;
  }
  const target = jiraSettings.value?.default_target;
  if (target?.project) {
    if (!jiraProjects.value.some(p => p.id === target.project!.id)) {
      jiraProjects.value.push(target.project);
    }
    selectedJiraProject.value = target.project.id;
  } else if (jiraProjects.value.length > 0 && !jiraSettings.value?.default_project) {
    selectedJiraProject.value = jiraProjects.value[0]!.id;
  }
  if (selectedJiraProject.value) {
    await onJiraProjectChange(target?.issue_type?.id);
  }
}

async function onJiraProjectChange(preferredIssueTypeId?: string) {
  if (!canUseJira.value || !selectedJiraProject.value) {
    issueTypes.value = [];
    selectedIssueType.value = '';
    await loadFields();
    return;
  }

  loadingIssueTypes.value = true;
  try {
    const response = await $fetch<{ issueTypes: JiraIssueType[] }>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/issuetypes/`,
      {
        method: 'GET',
        query: {
          jira_project: selectedJiraProject.value
        },
      }
    );
    const previousIssueTypeName = issueTypes.value.find(t => t.id === selectedIssueType.value)?.name || jiraSettings.value?.default_issue_type;
    issueTypes.value = response.issueTypes;

    const preferred = (typeof preferredIssueTypeId === 'string' && preferredIssueTypeId)
      ? issueTypes.value.find(t => t.id === preferredIssueTypeId)
      : undefined;
    const matchingIssueType = preferred || (previousIssueTypeName
      ? issueTypes.value.find(t => t.name.toLowerCase() === previousIssueTypeName.toLowerCase())
      : undefined);
    selectedIssueType.value = matchingIssueType?.id ?? (jiraSettings.value?.selection_mode === 'manual' ? '' : issueTypes.value[0]?.id ?? '');
  } catch (error: any) {
    errorToast(`Failed to load issue types: ${error.message || error}`);
  } finally {
    loadingIssueTypes.value = false;
  }
  await loadFields();
}

async function onIssueTypeChange() {
  await loadFields();
}

async function loadFields() {
  const requestId = ++fieldsRequestId;
  jiraFields.value = [];
  unsupportedRequiredFields.value = [];
  fieldValues.value = {};
  userItems.value = {};
  teamItems.value = {};
  if (!selectedJiraProject.value || !selectedIssueType.value) {
    return;
  }

  loadingFields.value = true;
  try {
    const response = await $fetch<{ fields: JiraField[]; unsupported_required: { key: string; name: string }[] }>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/createfields/`,
      {
        method: 'GET',
        query: {
          jira_project: selectedJiraProject.value,
          issue_type: selectedIssueType.value,
        },
      }
    );
    if (requestId !== fieldsRequestId) {
      return;
    }
    jiraFields.value = response.fields;
    unsupportedRequiredFields.value = response.unsupported_required || [];
    fieldValues.value = Object.fromEntries(response.fields.map(f => [f.key, ['multiselect', 'labels', 'multiuser'].includes(f.control) ? [] : null]));

    // Preload options of user and team pickers
    await Promise.all([
      ...response.fields.filter(f => f.control === 'user' || f.control === 'multiuser').map(f => searchUsers(f.key, '')),
      ...response.fields.filter(f => f.control === 'team').map(f => searchTeams(f.key)),
    ]);
  } catch (error: any) {
    errorToast(`Failed to load Jira fields: ${error.message || error}`);
  } finally {
    if (requestId === fieldsRequestId) {
      loadingFields.value = false;
    }
  }
}

function onUserSearch(key: string, query: string) {
  clearTimeout(userSearchTimers[key]);
  userSearchTimers[key] = setTimeout(() => searchUsers(key, query || ''), 300);
}

async function searchUsers(key: string, query: string) {
  if (!selectedProjectInfo.value) {
    return;
  }
  userLoading.value = { ...userLoading.value, [key]: true };
  try {
    const response = await $fetch<{ users: JiraUser[] }>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/users/`,
      { method: 'GET', query: { jira_project: selectedProjectInfo.value.key, field: key, query } }
    );
    // Keep the selected user in the list, otherwise the autocomplete shows the account ID
    const selectedIds = new Set([fieldValues.value[key]].flat().filter(Boolean));
    const selected = (userItems.value[key] || []).filter(u => selectedIds.has(u.accountId) && !response.users.some(r => r.accountId === u.accountId));
    userItems.value = { ...userItems.value, [key]: [...selected, ...response.users] };
  } catch {
    // Ignore autocomplete errors; the field stays usable
  } finally {
    userLoading.value = { ...userLoading.value, [key]: false };
  }
}

async function searchTeams(key: string) {
  if (!selectedProjectInfo.value) {
    return;
  }
  teamLoading.value = { ...teamLoading.value, [key]: true };
  try {
    const response = await $fetch<{ teams: JiraTeam[] }>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/teams/`,
      { method: 'GET', query: { jira_project: selectedProjectInfo.value.key, field: key, query: '' } }
    );
    teamItems.value = { ...teamItems.value, [key]: response.teams };
  } catch {
    // Ignore autocomplete errors; the field stays usable
  } finally {
    teamLoading.value = { ...teamLoading.value, [key]: false };
  }
}

async function exportToJira() {
  if (!canExport.value) {
    return;
  }

  exporting.value = true;
  try {
    // Prepare issues data
    const issues = selectedFindings.value.map((finding) => {
      const adfDescription = findingToADF(finding, projectType.value);
      
      return {
        finding: finding.id,
        summary: finding.data.title || 'Untitled Finding',
        description: adfDescription,
      };
    });

    // Send to backend
    const response = await $fetch<ExportResults>(
      `/api/plugins/${appConfig.pluginId}/api/projects/${project.value.id}/jira/export/`,
      {
        method: 'POST',
        body: {
          jira_project: selectedJiraProject.value,
          issue_type: selectedIssueType.value,
          issues,
          extra_fields: Object.fromEntries(
            jiraFields.value
              .map(f => [f.key, fieldValues.value[f.key]])
              .filter(([_key, value]) => !isEmptyValue(value))
          ),
        },
      }
    );

    exportResults.value = response;
    showResultsDialog.value = true;
    if (successfulIssues.value.length > 0) {
      successToast(`Successfully exported ${successfulIssues.value.length} finding(s) to Jira`);
    }
  } catch (error: any) {
    errorToast(`Export failed: ${error.message || error}`);
  } finally {
    exporting.value = false;
  }
}

function riskLevel(finding: PentestFinding) {
  return getFindingRiskLevel({ finding, projectType: projectType.value });
}

function getFindingTitle(findingId: string): string {
  const finding = findings.value.find(f => f.id === findingId);
  return finding?.data?.title || findingId;
}

const successfulIssues = computed(() => {
  return [
    ...exportResults.value.created.map(issue => ({ ...issue, status: 'created' })),
    ...exportResults.value.updated.map(issue => ({ ...issue, status: 'updated' })),
    ...exportResults.value.unchanged.map(issue => ({ ...issue, status: 'unchanged' })),
  ];
});

function getStatusColor(status: string): string {
  switch (status) {
    case 'created':
      return 'success';
    case 'updated':
      return 'info';
    case 'unchanged':
      return 'default';
    default:
      return 'default';
  }
}
</script>

<style lang="scss" scoped>
@use 'sass:map';
@use '@base/assets/settings' as settings;

@for $level from 1 through 5 {
  .finding-level-#{$level} {
    border-left: 0.4em solid map.get(settings.$risk-color-levels, $level);
  }
}

.finding-list {
  max-height: 500px;
  overflow-y: auto;
}

.select-all-checkbox:deep(.v-icon) {
  opacity: 1;
}
</style>
