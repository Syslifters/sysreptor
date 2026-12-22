<template>
  <v-form ref="form" class="h-100">
    <split-menu v-model="localSettings.defaultNotesDefinitionMenuSizePx" :content-props="{ class: 'pa-0 h-100' }">
      <template #menu>
        <notes-menu
          :title="props.title"
          :create-note="createNote"
          :perform-delete="deleteNote"
          :perform-import="props.performImport ? importNotes : undefined"
          :selected-notes="noteTreeRef?.selectedNotes"
          :readonly="props.readonly"
          :prevent-create-excalidraw="true"
        >
          <notes-sortable-tree
            ref="noteTreeRef"
            v-model="noteGroups"
            :selected="currentNote"
            @update:selected="selectNote"
            @update:checked="updateNoteChecked"
            :disabled="props.readonly"
          />
        </notes-menu>
      </template>
      <template #default>
        <full-height-page>
          <template #header>
            <edit-toolbar v-bind="props.toolbarAttrs" ref="toolbarRef" :form="form">
              <template #title v-if="currentNote">
                <div class="note-title-container">
                  <div>
                    <s-btn-icon
                      @click="currentNote.checked = currentNote.checked === null ? false : !currentNote.checked ? true : null"
                      :icon="currentNote.checked === null ? 'mdi-checkbox-blank-off-outline' : currentNote.checked ? 'mdi-checkbox-marked' : 'mdi-checkbox-blank-outline'"
                      :disabled="props.readonly"
                      density="comfortable"
                    />
                  </div>
                  <s-emoji-picker-field
                    v-if="currentNote.checked === null"
                    v-model="currentNote.icon_emoji"
                    :empty-icon="hasChildNotes ? 'mdi-folder-outline' : 'mdi-note-text-outline'"
                    :readonly="props.readonly"
                    density="comfortable"
                  />
              
                  <markdown-text-field-content
                    ref="titleRef"
                    v-model="currentNote.title"
                    :readonly="props.readonly"
                    :spellcheck-supported="true"
                    v-model:spellcheck-enabled="localSettings.designSpellcheckEnabled"
                    class="note-title"
                    v-bind="props.inputFieldAttrs"
                  />
                </div>
              </template>
              <template #context-menu v-if="currentNote">
                <btn-delete
                  :delete="() => deleteNote(currentNote!)"
                  :disabled="props.readonly"
                  button-variant="list-item"
                  color="error"
                />
              </template>
            </edit-toolbar>
          </template>
          <template #default>
            <markdown-page
              v-if="currentNote"
              ref="textRef"
              v-model="currentNote.text"
              :readonly="props.readonly"
              v-model:spellcheck-enabled="localSettings.designSpellcheckEnabled"
              v-model:markdown-editor-mode="localSettings.designMarkdownEditorMode"
              v-bind="props.inputFieldAttrs"
            />
            <v-empty-state v-else>
              <template #media>
                <img src="@base/assets/dino/project.svg" alt="" class="img-raptor" />
              </template>
              <template #text>
                <strong>{{ props.emptyText }}</strong>
              </template>
            </v-empty-state>
          </template>
        </full-height-page>
      </template>
    </split-menu>
  </v-form>
</template>

<script setup lang="ts">
import { VForm } from 'vuetify/components';
import { uuidv4 } from "@base/utils/helpers";

const localSettings = useLocalSettings();

const notes = defineModel<NoteBase[]>({ required: true });
const props = defineProps<{
  title?: string;
  emptyText?: string;
  readonly?: boolean;
  toolbarAttrs?: Record<string, any>;
  inputFieldAttrs?: Record<string, any>;
  performImport?: (files: File[]) => Promise<NoteBase|null|undefined>;
}>();

function setNotes(value: NoteBase[]) {
  notes.value.splice(0, notes.value.length, ...value);
}

const currentNote = ref<NoteBase|null>(null);
const hasChildNotes = computed(() => notes.value.some(n => n.parent === currentNote.value?.id));
const noteGroups = computed({
  get: () => groupNotes(notes.value),
  set: (val) => {
    const sortedNotes = [] as NoteBase[];
    sortNotes(val, (n) => { 
      sortedNotes.push(n); 
    });
    setNotes(sortedNotes);
    currentNote.value = notes.value.find(n => n.id === currentNote.value?.id) || null;
  },
})

const toolbarRef = useTemplateRef('toolbarRef');
const noteTreeRef = useTemplateRef('noteTreeRef');
const form = useTemplateRef('form');
const titleRef = useTemplateRef('titleRef');
const textRef = useTemplateRef('textRef');
async function createNote(data?: Partial<NoteBase>) {
  const newNote = {
    id: uuidv4(),
    parent: null,
    order: noteGroups.value.length + 1,
    checked: null,
    icon_emoji: null,
    title: 'New Note',
    text: '',
    ...data,
    type: NoteType.TEXT,
  } as NoteBase;

  if (currentNote.value) {
    // Insert after current note
    newNote.parent = currentNote.value.parent;
    newNote.order = currentNote.value.order + 1;
    newNote.checked = [true, false].includes(currentNote.value.checked as any) ? false : null;
    // Make space after current note
    for (const n of notes.value) {
      if (n.parent === newNote.parent && n.order >= newNote.order) {
        n.order += 1;
      }
    }
  }
  notes.value.push(newNote);
  currentNote.value = notes.value.find(n => n.id === newNote.id) || null;
  await nextTick();
  titleRef.value?.focus();
}
function deleteNote(note: NoteBase) {
  // Recursively delete child notes
  notes.value
    .filter(n => n.parent === note.id)
    .forEach(n => deleteNote(n));

  // Delete note
  setNotes(notes.value.filter(n => n.id !== note.id));
  if (currentNote.value?.id === note.id) {
    currentNote.value = null;
  }
}
async function importNotes(files: File[]) {
  if (props.readonly || files.length === 0) {
    return;
  }
  const note = await props.performImport!(files);
  if (note) {
    currentNote.value = notes.value.find(n => n.id === note.id) || null;
  }
}

function updateNoteChecked(note: NoteBase) {
  const dn = notes.value.find(n => n.id === note.id);
  if (dn) {
    dn.checked = note.checked;
  }
}
async function selectNote(note: NoteBase|null) {
  currentNote.value = note ? notes.value.find(n => n.id === note.id) || null : null;
  await nextTick();
  textRef.value?.focus();
}

defineExpose({
  toolbarRef,
});
</script>

<style scoped lang="scss">
.note-title-container {
  display: flex;
  flex-direction: row;
  align-items: center;
  
  & > * {
    flex-shrink: 0;
  }

  .note-title {
    flex-grow: 1;
    flex-shrink: 1;
    min-width: 0;
    margin-left: 0.25em;
    margin-right: 0.25em;
  }
}

.img-raptor {
  width: 30em;
  max-width: 50%;
  max-height: 50vh;
  pointer-events: none;
  user-select: none;
  margin-left: auto;
  margin-right: auto;
}
</style>
