<template>
  <s-input
    ref="inputRef"
    v-model="modelValue"
    class="v-text-field"
    :rules="[validateJsonRule]"
    validate-on="input lazy"
    v-bind="$attrs"
  >
    <template #default="{ id, isDirty, isDisabled, isReadonly, isValid }">
      <s-field
        v-bind="$attrs"
        v-model:focused="isFocused"
        :id="id.value"
        :dirty="isDirty.value"
        :active="true"
        :disabled="isDisabled.value"
        :readonly="isReadonly.value"
        :error="isValid.value === false"
        @click="onControlClick"
      >
        <template #label v-if="$slots.label"><slot name="label" /></template>
        <template #default="{ props: fieldProps, focus, blur }">
          <markdown-json-field-content
            ref="editorRef"
            v-model="modelValue"
            :schema="props.schema"
            v-bind="{ ...markdownProps, ...$attrs, ...fieldProps }"
            @focus="focus()"
            @blur="blur()"
            v-intersect.once="onIntersect"
          />
        </template>
      </s-field>
    </template>
  </s-input>
</template>

<script setup lang="ts">
import { debounce } from 'lodash-es';
import type { MarkdownProps } from '@/composables/markdown';
import { useJsonSchemaValidation } from '@/composables/jsonSchema';

defineOptions({
  inheritAttrs: false,
});

const modelValue = defineModel<string|null>({ default: null });
const props = defineProps<MarkdownProps & {
  schema?: Record<string, any>|null;
}>();

const editorRef = useTemplateRef('editorRef');
const inputRef = useTemplateRef<{ validate: () => Promise<{ valid: boolean }> }|null>('inputRef');
const isFocused = ref(false);

const markdownProps = computed(() => {
  const { schema: _schema, ...rest } = props;
  return rest;
});

const { validate: validateJsonSchema } = useJsonSchemaValidation();
const validationResult = ref<true|string>(true);

async function computeValidation(value: string|null|undefined): Promise<true|string> {
  if (!value) {
    return true;
  }
  if (!props.schema) {
    try {
      JSON.parse(value);
      return true;
    } catch (e: any) {
      return `Invalid JSON: ${e.message}`;
    }
  }

  try {
    const result = await validateJsonSchema(value, props.schema);
    if (result.parseError !== undefined) {
      return `Invalid JSON: ${result.parseError}`;
    } else if (!result.valid) {
      const msg = result.details[0]?.message;
      return msg ? 
        `Invalid data: JSON schema: ${msg}` : 
        'Invalid data: JSON schema';
    }
  } catch (e: any) {
    return e.message;
  }
  return true;
}

let validationCounter = 0;
const runValidation = debounce(async (value: string|null|undefined) => {
  const validationId = ++validationCounter;
  const result = await computeValidation(value);
  if (validationId !== validationCounter) {
    // A newer validation was started in the meantime
    return;
  }
  validationResult.value = result;
  inputRef.value?.validate();
}, 1000);

watch(modelValue, (value) => {
  runValidation(value);
}, { immediate: true });

watch(() => props.schema, () => {
  runValidation(modelValue.value);
});

function validateJsonRule(_value: string|null) {
  return validationResult.value;
}

function onControlClick() {
  editorRef.value?.focus();
}

const attrs = useAttrs();
function onIntersect() {
  if (attrs.autofocus && !attrs.disabled) {
    editorRef.value?.focus();
  }
}

onBeforeUnmount(() => {
  runValidation.cancel();
});
</script>

<style lang="scss" scoped>
.v-field__input {
  padding: 0 1px;
  cursor: initial;
  row-gap: 0;
}
</style>
