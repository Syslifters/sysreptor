<template>
  <Draggable
    :model-value="results"
    update-behavior="disabled"
    :disable-drag="true"
    :disable-drop="true"
    :tree-line="false"
    :indent="20"
    :virtualization="true"
    :item-size="virtualListItemSize"
    :buffer="3 * (NOTE_HEIGHT_PX + MAX_MATCHES_PER_NOTE * MATCH_HEIGHT_PX)"
    class="h-100"
  >
    <template #default="{ node: { item: note }, stat }">
      <v-list-item
        :to="noteUrl(note)"
        :ripple="false"
        draggable="false"
        class="note-list-item"
      >
        <template #prepend>
          <div class="note-list-children-icon">
            <v-icon
              v-if="stat.children.length > 0"
              @click.stop.prevent="stat.open = !stat.open"
              :icon="stat.open ? 'mdi-menu-down' : 'mdi-menu-right'"
            />
          </div>
          <div class="note-icon">
            <v-icon v-if="note.checked === true" size="small" class="text-disabled" icon="mdi-checkbox-marked" />
            <v-icon v-else-if="note.checked === false" size="small" class="text-disabled" icon="mdi-checkbox-blank-outline" />
            <s-emoji v-else-if="note.icon_emoji" :value="note.icon_emoji" size="small" class="emoji-icon" />
            <v-icon v-else-if="stat.children.length > 0" size="small" class="text-disabled" icon="mdi-folder-outline" />
            <v-icon v-else size="small" class="text-disabled" icon="mdi-note-text-outline" />
          </div>
        </template>
        <template #default>
          <v-list-item-title class="text-body-medium">{{ note.title }}</v-list-item-title>
        </template>
      </v-list-item>

      <search-match-list
        :result="stat.data"
        :to-prefix="noteUrl(note)"
        :max-matches="MAX_MATCHES_PER_NOTE"
        class="match-list"
      />
    </template>
  </Draggable>
</template>

<script setup lang="ts">
import { Draggable } from "@he-tree/vue";
import '@he-tree/vue/style/default.css';
import { searchNotes } from '~/utils/search';

const NOTE_HEIGHT_PX = 32;
const MATCH_HEIGHT_PX = 24;
const MAX_MATCHES_PER_NOTE = 10;

const props = defineProps<{
  notes: NoteBase[];
  search?: string|null;
  toPrefix: string;
}>();

const searchDebounced = computedDebounced(() => props.search ?? null, { debounce: 300 });
const results = computed(() => searchNotes(props.notes.map(n => toRaw(n)), searchDebounced.value, MAX_MATCHES_PER_NOTE));

function noteUrl(note: NoteBase,) {
  return `${props.toPrefix}${note.id}/`;
}

function virtualListItemSize(stat: { data?: SearchResult<NoteBase> }, _index: number) {
  return stat?.data ? 
    (NOTE_HEIGHT_PX + Math.min(stat.data.matches.length, MAX_MATCHES_PER_NOTE) * MATCH_HEIGHT_PX) : 
    NOTE_HEIGHT_PX;
}

</script>

<style scoped lang="scss">
.note-list-item {
  min-height: calc(v-bind(NOTE_HEIGHT_PX) * 1px);
  padding-left: 0;

  .note-list-children-icon {
    width: 1.5rem;
    min-width: 1.5rem;
    height: 1.5rem;

    :deep(.v-icon) {
      width: 1.5rem;
    }
  }

  .note-icon {
    width: 1.5rem;
    height: 1.5rem;

    .emoji-icon {
      padding-top: 2px;
    }
  }
}

.match-list {
  padding-left: 1.2rem;

  :deep(.v-list-item) {
    min-height: calc(v-bind(MATCH_HEIGHT_PX) * 1px);
  }
}
</style>
