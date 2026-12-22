<template>
  <notes-tree-editor
    ref="editorRef"
    v-model="projectType.default_notes"
    title="Initial Notes"
    empty-text="Define initial notes applied to new projects"
    :readonly="readonly"
    :toolbar-attrs="toolbarAttrs"
    :input-field-attrs="inputFieldAttrs"
    :perform-import="importNotes"
  />
</template>

<script setup lang="ts">
const editorRef = useTemplateRef('editorRef');
const toolbarRef = computed(() => editorRef.value?.toolbarRef);
const { projectType, toolbarAttrs, inputFieldAttrs, readonly } = useProjectTypeLockEdit(await useProjectTypeLockEditOptions({
  toolbarRef: toolbarRef as any,
  save: true,
  saveFields: ['default_notes'],
}));

async function importNotes(files: File[]) {
  // Force save before performing server-side import
  await toolbarRef.value!.performSave();

  const results = await bulkAction(
    files,
    file => uploadFileHelper<NoteBase[]>(`/api/v1/projecttypes/${projectType.value.id}/import-notes/`, file),
    f => `Import failed for "${f.name}"`,
  );
  for (const res of results) {
    if (res) {
      projectType.value.default_notes.push(...res);
    }
  }
  const note = results.find(r => r)?.find(n => n.parent === null);
  if (!note) {
    return null;
  }

  toolbarRef.value?.resetComponent({ keepLock: true });
  return note;
}
</script>
