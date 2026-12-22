<template>
  <s-card class="mt-4">
    <v-card-item>
      <v-card-title class="text-body-large"><slot name="label">{{ props.label }}</slot></v-card-title>
      <v-card-subtitle v-if="props.helpText" class="help-text">{{ props.helpText }}</v-card-subtitle>
    </v-card-item>
    <v-card-text>
      <v-alert v-if="errorList.length > 0" color="error" class="mb-4" data-testid="agent-skills-errors">
        <ul>
          <li v-for="e in errorList" :key="e">{{ e }}</li>
        </ul>
      </v-alert>

      <div class="d-flex align-center ga-4">
        <s-btn-secondary
          @click="dialogVisible = true"
          :prepend-icon="props.disabled ? 'mdi-eye' : 'mdi-pencil'"
          :text="props.disabled ? 'View skills' : 'Edit skills'"
          data-testid="edit-agent-skills"
        />
        <span data-testid="agent-skills-summary">
          {{ skillNames.length }} {{ skillNames.length === 1 ? 'skill' : 'skills' }} configured<template v-if="skillNames.length > 0">: {{ skillNames.join(', ') }}</template>
        </span>
      </div>
    </v-card-text>

    <s-dialog
      v-model="dialogVisible"
      persistent
      width="90vw"
      max-width="90vw"
      height="90vh"
      close-text="Close"
      data-testid="agent-skills-dialog"
    >
      <template #title>Global Agent Skills</template>
      <template #default>
      <v-divider />
        <div class="flex-grow-height">
          <notes-tree-editor
            v-model="notes"
            title="Skills"
            empty-text="Define skills available to the AI agent in all projects"
            :readonly="props.disabled"
            :input-field-attrs="inputFieldAttrs"
            :perform-import="importSkills"
          />
        </div>
      </template>
    </s-dialog>
  </s-card>
</template>

<script setup lang="ts">
const modelValue = defineModel<string|null>({ default: null });
const props = defineProps<{
  label?: string;
  helpText?: string|null;
  disabled?: boolean;
  errorMessages?: string|string[]|null;
}>();

const dialogVisible = ref(false);
const errorList = computed(() => props.errorMessages ? [props.errorMessages].flat() : []);

function parseAgentSkills(value?: string|null): NoteBase[] {
  try {
    const notes = JSON.parse(value || '[]');
    if (!Array.isArray(notes)) {
      return [];
    }
    // Fill fields that are optional in the settings format
    return notes.map(n => ({ type: NoteType.TEXT, parent: null, checked: null, icon_emoji: null, ...n }));
  } catch {
    // Invalid values are treated as no skills
    return [];
  }
}
const notes = ref<NoteBase[]>([]);
let syncedJson: string|null = null;
watch(modelValue, (value) => {
  if (value !== syncedJson) {
    notes.value = parseAgentSkills(value);
    syncedJson = JSON.stringify(notes.value);
  }
}, { immediate: true });
watch(notes, (value) => {
  const json = JSON.stringify(value);
  if (!props.disabled && json !== syncedJson) {
    syncedJson = json;
    modelValue.value = json;
  }
}, { deep: true });
const skillNames = computed(() => groupNotes(notes.value)
  .filter(g => g.children.some(c => c.note.title.trim() === 'SKILL.md'))
  .map(g => g.note.title));

const inputFieldAttrs = {
  lang: 'auto',
  spellcheckSupported: false,
};

async function importSkills(files: File[]) {
  const results = await bulkAction(
    files,
    file => uploadFileHelper<{ notes: NoteBase[], warnings: string[] }>('/api/v1/utils/configuration/parse-agent-skills/', file),
    f => `Import failed for "${f.name}"`,
  );
  for (const [idx, res] of results.entries()) {
    if (!res) {
      continue;
    }
    const fileName = files[idx]!.name;
    res.warnings.forEach(w => warningToast(`"${fileName}": ${w}`));
    if (res.notes.length === 0) {
      warningToast(`No skills found in "${fileName}"`);
      continue;
    }
    // Append imported notes after the existing top-level notes (imported top-level notes are numbered 1..n)
    const lastOrder = Math.max(0, ...notes.value.filter(n => !n.parent).map(n => n.order));
    notes.value = [...notes.value, ...res.notes.map(n => n.parent ? n : { ...n, order: lastOrder + n.order })];
  }
  // Notes are passed to the editor on the next render
  await nextTick();
  return results.find(r => r?.notes.length)?.notes.find(n => !n.parent);
}
</script>

<style lang="scss" scoped>
.help-text {
  white-space: normal;
}
</style>
