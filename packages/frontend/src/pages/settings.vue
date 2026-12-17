<template>
  <full-height-page>
    <v-container class="pt-0">
      <v-form ref="form" class="h-100">
        <edit-toolbar v-bind="toolbarAttrs" />

        <s-card v-for="group in coreConfigGroups" :key="group.title" class="mt-4">
          <v-card-title>
            <component :is="group.professional_only ? ProInfo : 'span'">
              <v-icon start :icon="group.icon || 'mdi-cog'" />
              {{ group.title }}
            </component>
          </v-card-title>
          <v-card-text>
            <v-alert 
              v-if="group.danger"
              type="warning"
              title="Danger Zone"
              text="Changing these settings might prevent users from accessing the application."
              density="compact"
              class="mb-6"
            />

            <div v-for="field in group.fields" :key="field.id">
              <dynamic-input-field 
                v-model="configurationValues[field.id]"
                :definition="field"
                :disabled="field.read_only || field.set_in_env || (field.professional_only && !apiSettings.isProfessionalLicense)"
                :error-message="errorMessages?.[field.id]"
                v-bind="{...fieldAttrs, ...((field.read_only || field.set_in_env) ? { rules: [] } : {}) }"
              >
                <template #label>
                  <v-tooltip :disabled="!field.set_in_env">
                    <template #activator="{props: tooltipProps}">
                      <span v-bind="tooltipProps" :class="{'info-env': field.set_in_env}">
                        <pro-info v-if="field.professional_only">{{ field.id }}</pro-info>
                        <span v-else>{{ field.id }}</span>
                        <span v-if="configurationFieldDefault(field)" class="text-body-small ml-2">{{ configurationFieldDefault(field) }}</span>
                        <v-icon v-if="field.set_in_env" end icon="mdi-cog-off" />
                      </span>
                    </template>
                    <template #default>
                      This setting is configured as environment variable.<br>
                      Update the value of the environment variable <v-code>{{ field.id }}</v-code> in <v-code>app.env</v-code><br>
                      or remove it from <v-code>app.env</v-code> to be able to change it here.
                    </template>
                  </v-tooltip>
                </template>
              </dynamic-input-field>
            </div>
          </v-card-text>  
        </s-card>

        <v-divider class="mt-8 mb-8" />

        <s-card v-for="plugin in configurationDefinition.plugins" :key="plugin.id" class="mt-4">
          <v-card-title>
            <component :is="plugin.professional_only ? ProInfo : 'span'">
              <v-icon start icon="mdi-puzzle" />
              Plugin {{ plugin.name }}
            </component>
          </v-card-title>
          <v-card-text v-if="plugin.description" class="pb-0">
            <markdown-preview :value="plugin.description" />
          </v-card-text>
          <v-card-text>
            <s-checkbox
              :model-value="isPluginEnabled(plugin)"
              @update:model-value="setPluginEnabled(plugin, $event)"
              :disabled="enabledPluginsSetInEnv || (plugin.professional_only && !apiSettings.isProfessionalLicense)"
              label="Is plugin enabled?"
            >
              <template #label>
                <v-tooltip>
                  <template #activator="{props: tooltipProps}">
                    <span :class="{'info-env': enabledPluginsSetInEnv}" v-bind="tooltipProps">
                      Is plugin enabled?
                      <v-icon v-if="enabledPluginsSetInEnv" end icon="mdi-cog-off" />
                    </span>
                  </template>
                  <template #default>
                    <template v-if="enabledPluginsSetInEnv">
                      Plugins can be enabled by configuring the environment variable <v-code>ENABLED_PLUGINS</v-code> in <v-code>app.env</v-code>.<br>
                      Add the plugin name to the environment variable: e.g. <v-code>ENABLED_PLUGINS="{{ plugin.name }},other-plugin,..."</v-code>
                    </template>
                    <template v-else>
                      Enable or disable this plugin for the application.
                    </template>
                  </template>
                </v-tooltip>
              </template>
            </s-checkbox>
            <div v-if="plugin.configuration_helper_url && isPluginEnabled(plugin)" class="d-flex align-center flex-wrap ga-4 mb-4">
              <s-btn-secondary
                @click="testPluginConnection(plugin)"
                :loading="pluginConnection[plugin.id]?.loading"
                prepend-icon="mdi-connection"
                text="Test Connection"
              />
              <span v-if="pluginConnection[plugin.id]?.success === true" class="text-success">
                <v-icon icon="mdi-check-circle" start />{{ pluginConnection[plugin.id]?.message }}
              </span>
              <span v-else-if="pluginConnection[plugin.id]?.success === false" class="text-error">
                <v-icon icon="mdi-alert-circle" start />{{ pluginConnection[plugin.id]?.message }}
              </span>
            </div>
            <div v-for="field in plugin.fields.filter(f => isPluginFieldVisible(plugin, f))" :key="field.id">
              <div v-if="field.choices_source && field.type === FieldDataType.STRING" class="mt-4">
                <s-autocomplete
                  v-model="configurationValues[field.id]"
                  :items="pluginFieldChoices(field)"
                  item-title="title"
                  item-value="value"
                  :label="field.id"
                  :loading="fieldChoicesLoading[field.id]"
                  :disabled="field.read_only || field.set_in_env || ((plugin.professional_only || field.professional_only) && !apiSettings.isProfessionalLicense)"
                  :hint="fieldChoicesError[field.id] || field.help_text || undefined"
                  :error-messages="errorMessages?.[field.id]"
                  persistent-hint
                  clearable
                  @update:model-value="configurationValues[field.id] = $event ?? ''"
                />
              </div>
              <dynamic-input-field 
                v-else
                v-model="configurationValues[field.id]"
                :definition="field"
                :disabled="field.read_only || field.set_in_env || ((plugin.professional_only || field.professional_only) && !apiSettings.isProfessionalLicense)"
                :rules="(field.read_only || field.set_in_env) ? [] : undefined"
                :error-messages="errorMessages?.[field.id]"
                v-bind="{...fieldAttrs, ...((field.read_only || field.set_in_env) ? { rules: [] } : {}) }"
              >
                <template #label>
                  <v-tooltip :disabled="!field.set_in_env">
                    <template #activator="{props: tooltipProps}">
                      <span v-bind="tooltipProps" :class="{'info-env': field.set_in_env}">
                        <pro-info v-if="plugin.professional_only || field.professional_only">{{ field.id }}</pro-info>
                        <span v-else>{{ field.id }}</span>
                        <span v-if="configurationFieldDefault(field)" class="text-body-small ml-2">{{ configurationFieldDefault(field) }}</span>
                        <v-icon v-if="field.set_in_env" end icon="mdi-cog-off" />
                      </span>
                    </template>
                    <template #default>
                      This setting is configured as environment variable.<br>
                      Update the value of the environment variable <v-code>{{ field.id }}</v-code> in <v-code>app.env</v-code><br>
                      or remove it from <v-code>app.env</v-code> to be able to change it here.
                    </template>
                  </v-tooltip>
                </template>
              </dynamic-input-field>
            </div>
            <v-alert
              v-if="plugin.fields.some(f => !isPluginFieldVisible(plugin, f)) && isPluginEnabled(plugin)"
              type="info"
              variant="tonal"
              density="compact"
              class="mt-4"
              text="Test the connection to configure further settings."
            />
          </v-card-text>
        </s-card>

      </v-form>
    </v-container>
  </full-height-page>
</template>

<script setup lang="ts">
import { cloneDeep, debounce, isEqual, sortBy } from 'lodash-es';
import { VForm } from 'vuetify/components';
import ProInfo from '@base/components/ProInfo.vue';
import { wait } from '@base/utils/helpers';

export type ConfigurationFieldDefinition = FieldDefinition & {
  group?: string;
  set_in_env?: boolean;
  professional_only?: boolean;
  read_only?: boolean;
  requires_connection_test?: boolean;
  choices_source?: boolean;
  choices_depends_on?: string[];
}

type ConfigurationChoice = { value: string; title: string };

export type PluginConfigurationDefinition = {
  id: string;
  name: string;
  description?: string|null;
  professional_only: boolean;
  enabled: boolean;
  fields: ConfigurationFieldDefinition[];
  configuration_helper_url?: string|null;
}

export type ConfigurationDefinition = {
  core: ConfigurationFieldDefinition[];
  plugins: PluginConfigurationDefinition[];
}

definePageMeta({
  title: 'Settings',
  toplevel: true,
});
useAppBar({ breadcrumbs: [{ title: 'Settings', to: '/settings/' }] });

const apiSettings = useApiSettings();

const configurationDefinition = await useFetchE<ConfigurationDefinition>('/api/v1/utils/configuration/definition/', { method: 'GET' });
const configurationValues = await useFetchE<Record<string, any>>('/api/v1/utils/configuration/', { method: 'GET', deep: true });

const lastSavedEnabledPlugins = ref(cloneDeep(configurationValues.value?.ENABLED_PLUGINS));
const enabledPluginsSetInEnv = computed(() => configurationDefinition.value.core.find(f => f.id === 'ENABLED_PLUGINS')?.set_in_env === true);
const enabledPlugins = computed(() => {
  const v = configurationValues.value?.ENABLED_PLUGINS;
  return Array.isArray(v) ? v.filter(p => typeof p === 'string') : [];
});

function isPluginEnabled(plugin: PluginConfigurationDefinition): boolean {
  if (plugin.professional_only && !apiSettings.isProfessionalLicense) {
    return false;
  }
  return enabledPlugins.value.includes(plugin.name) || 
         enabledPlugins.value.includes(plugin.id) || 
         enabledPlugins.value.includes('*');
}

function setPluginEnabled(plugin: PluginConfigurationDefinition, enabled: boolean) {
  const allPluginNames = configurationDefinition.value.plugins.map(p => p.name);
  let current = [...enabledPlugins.value];
  if (current.includes('*')) {
    current = allPluginNames;
  }

  if (enabled) {
    if (!current.includes(plugin.name)) {
      current = [...current, plugin.name];
    }
  } else {
    current = current.filter(p => ![plugin.name, plugin.id].includes(p));
  }
  configurationValues.value['ENABLED_PLUGINS'] = sortBy(current);
}
// Plugin configuration helper: test connection and load choices from the plugin API
const pluginConnection = ref<Record<string, { loading: boolean; success: boolean|null; message: string|null }>>({});
const fieldChoices = ref<Record<string, ConfigurationChoice[]>>({});
const fieldChoicesLoading = ref<Record<string, boolean>>({});
const fieldChoicesError = ref<Record<string, string|null>>({});

function pluginHelperUrl(plugin: PluginConfigurationDefinition, action: string) {
  return `/api/plugins/${plugin.id}/api/${plugin.configuration_helper_url}${action}/`;
}
function pluginValues(plugin: PluginConfigurationDefinition) {
  return Object.fromEntries(plugin.fields.map(f => [f.id, configurationValues.value[f.id]]));
}
function isPluginFieldVisible(plugin: PluginConfigurationDefinition, field: ConfigurationFieldDefinition) {
  return !field.requires_connection_test || !plugin.configuration_helper_url || pluginConnection.value[plugin.id]?.success === true;
}
function pluginFieldChoices(field: ConfigurationFieldDefinition): ConfigurationChoice[] {
  const choices = fieldChoices.value[field.id] || [];
  const value = configurationValues.value[field.id];
  // Keep the current value selectable, even if it is not (or not yet) in the loaded choices
  if (value && !choices.some(c => c.value === value)) {
    return [{ value, title: value }, ...choices];
  }
  return choices;
}

async function testPluginConnection(plugin: PluginConfigurationDefinition) {
  pluginConnection.value[plugin.id] = { loading: true, success: null, message: null };
  try {
    const res = await $fetch<{ success: boolean; message: string }>(pluginHelperUrl(plugin, 'test'), {
      method: 'POST',
      body: { values: pluginValues(plugin) },
    });
    pluginConnection.value[plugin.id] = { loading: false, success: res.success, message: res.message };
    if (res.success) {
      await Promise.all(plugin.fields.filter(f => f.choices_source).map(f => loadFieldChoices(plugin, f)));
    }
  } catch (error: any) {
    const data = error?.data;
    const message = data?.detail || (Array.isArray(data) ? data.join(' ') : null) || error?.message || String(error);
    pluginConnection.value[plugin.id] = { loading: false, success: false, message };
  }
}

async function loadFieldChoices(plugin: PluginConfigurationDefinition, field: ConfigurationFieldDefinition) {
  loadedChoicesDeps[field.id] = choicesDeps(field);
  fieldChoicesLoading.value[field.id] = true;
  try {
    const res = await $fetch<{ choices: ConfigurationChoice[]; error?: string }>(pluginHelperUrl(plugin, 'choices'), {
      method: 'POST',
      body: { field: field.id, values: pluginValues(plugin) },
    });
    fieldChoices.value[field.id] = res.choices;
    fieldChoicesError.value[field.id] = res.error || null;
  } catch (error: any) {
    fieldChoices.value[field.id] = [];
    fieldChoicesError.value[field.id] = error?.data?.detail || error?.message || String(error);
  } finally {
    fieldChoicesLoading.value[field.id] = false;
  }
}

// Reload choices when a field they depend on changes
const loadedChoicesDeps: Record<string, string> = {};
function choicesDeps(field: ConfigurationFieldDefinition) {
  return JSON.stringify((field.choices_depends_on || []).map(d => configurationValues.value[d] ?? null));
}
const reloadChangedChoices = debounce(() => {
  for (const plugin of configurationDefinition.value.plugins) {
    if (!plugin.configuration_helper_url || !pluginConnection.value[plugin.id]?.success) {
      continue;
    }
    for (const field of plugin.fields.filter(f => f.choices_source && f.choices_depends_on?.length)) {
      if (loadedChoicesDeps[field.id] !== choicesDeps(field)) {
        loadFieldChoices(plugin, field);
      }
    }
  }
}, 500);
watch(
  () => configurationDefinition.value.plugins.flatMap(p => p.fields.filter(f => f.choices_depends_on?.length).map(choicesDeps)).join('|'),
  () => reloadChangedChoices(),
);

onMounted(async () => {
  // Test the connection of configured plugins to show their connection-dependent settings
  await Promise.all(configurationDefinition.value.plugins
    .filter(p => p.configuration_helper_url && isPluginEnabled(p))
    .map(p => testPluginConnection(p)));
});

const coreConfigGroups = computed(() => {
  const coreGroups = [
    {
      group: 'other',
      title: 'Application Settings',
      professional_only: false,
    },
    {
      group: 'sharing',
      title: 'Sharing Settings',
      icon: 'mdi-share-variant',
      professional_only: false,
    },
    {
      group: 'language',
      title: 'Language and Spellcheck Settings',
      icon: 'mdi-translate',
      professional_only: false,
    },
    {
      group: 'archiving',
      title: 'Archiving Settings',
      icon: 'mdi-folder-lock',
      professional_only: true,
    },
    {
      group: 'auth',
      title: 'Authentication Settings',
      icon: 'mdi-account',
      professional_only: true,
      danger: true,
    },
    {
      group: 'permissions',
      title: 'Permission Settings',
      professional_only: true,
    },
    {
      group: 'ai_agent',
      title: 'AI Agent Settings',
      professional_only: true,
    },
  ]

  return coreGroups.map(group => ({
    ...group,
    fields: configurationDefinition.value.core.filter(d => d.group === group.group || (group.group === 'general' && !d.group)),
  })).filter(group => group.fields.length > 0);
});

const form = useTemplateRef<VForm>('form');
const { toolbarAttrs } = useLockEdit({
  form,
  data: configurationValues,
  performSave,
})

const markdownEditorMode = ref(MarkdownEditorMode.MARKDOWN);
const fieldAttrs = computed(() => ({
  lang: 'auto',
  spellcheckSupported: false,
  markdownEditorMode: markdownEditorMode.value,
  'onUpdate:markdownEditorMode': (v: MarkdownEditorMode) => { markdownEditorMode.value = v; },
}));

const errorMessages = ref<any|null>(null);

async function performSave(data: Record<string, any>) {
  try {
    configurationValues.value = await $fetch<Record<string, any>>('/api/v1/utils/configuration/', {
      method: 'PATCH',
      body: data,
    });
    errorMessages.value = null;

    // Wait some time to ensure server worker processes began restarting
    await wait(2000);
    // Reload frontend settings
    await apiSettings.fetchSettings();

    // Reload frontend to re-initialize plugins
    if (!isEqual(lastSavedEnabledPlugins.value, data.ENABLED_PLUGINS)) {
      await wait(5000);
      window.location.reload();
    }
    lastSavedEnabledPlugins.value = cloneDeep(configurationValues.value?.ENABLED_PLUGINS);
  } catch (error: any) {
    errorMessages.value = error?.data
    throw error;
  }
}


function configurationFieldDefault(field: FieldDefinition) {
  if ([FieldDataType.BOOLEAN, FieldDataType.NUMBER].includes(field.type) || (field.type === FieldDataType.STRING && field.default === null)) {
    return `(default: ${field.default})`;
  } else if ([FieldDataType.STRING].includes(field.type)) {
    return `(default: "${field.default}")`;
  }
  return null;
}
</script>

<style lang="scss" scoped>
.info-env {
  pointer-events: all;
}
</style>
