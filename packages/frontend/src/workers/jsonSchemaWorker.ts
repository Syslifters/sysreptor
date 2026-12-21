import { validateJsonSchema } from "@sysreptor/markdown/editor/jsonSchemaValidation";

onmessage = (e: MessageEvent<{ messageId: string, options: { value: string, schema: string } }>) => {
  try {
    const result = validateJsonSchema(e.data.options.value, JSON.parse(e.data.options.schema));
    postMessage({ messageId: e.data.messageId, status: 'success', result })
  } catch (error) {
    postMessage({ messageId: e.data.messageId, status: 'error', error });
  }
};
