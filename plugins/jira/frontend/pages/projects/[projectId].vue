<template>
  <v-container fluid class="pa-4">
    <v-row>
      <v-col cols="12">
        <h1 class="text-headline-large font-weight-bold ma-0">Export to Jira</h1>
        <p class="text-body-large mt-2">
          Export selected findings from {{ project.name }} to Jira as issues.
        </p>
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
          :disabled="loadingProjects"
          @update:model-value="onJiraProjectChange"
          hint="Select the Jira project to export findings to"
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
          :disabled="!selectedJiraProject || loadingIssueTypes"
          hint="Select the type of issue to create (e.g., Bug, Task)"
          persistent-hint
        />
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
                :disabled="findings.length === 0"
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

const canExport = computed(() => 
  auth.hasPermission(UserPermission.PROJECT_EXPORT) &&
  selectedJiraProject.value &&
  selectedIssueType.value &&
  selectedFindings.value.length > 0 &&
  !exporting.value
);

function selectAllFindings() {
  selectedFindings.value = [...findings.value];
}

function clearFindingSelection() {
  selectedFindings.value = [];
}

// Load Jira projects on mount
onMounted(async () => {
  await loadJiraProjects();
});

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

  if (jiraProjects.value.length > 0) {
    selectedJiraProject.value = jiraProjects.value[0]!.id;
    await onJiraProjectChange();
  }
}

function filterJiraProject(value: string, query: string, item?: { raw?: JiraProject }) {
  const project = item?.raw;
  if (!project) {
    return false;
  }
  const q = query.toLocaleLowerCase();
  return project.name.toLocaleLowerCase().includes(q)
    || project.key.toLocaleLowerCase().includes(q);
}

async function onJiraProjectChange() {
  if (!selectedJiraProject.value) {
    issueTypes.value = [];
    selectedIssueType.value = '';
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
    const previousIssueTypeName = issueTypes.value.find(t => t.id === selectedIssueType.value)?.name;
    issueTypes.value = response.issueTypes;

    const matchingIssueType = previousIssueTypeName
      ? issueTypes.value.find(t => t.name === previousIssueTypeName)
      : undefined;
    selectedIssueType.value = matchingIssueType?.id ?? issueTypes.value[0]?.id ?? '';
  } catch (error: any) {
    errorToast(`Failed to load issue types: ${error.message || error}`);
  } finally {
    loadingIssueTypes.value = false;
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
