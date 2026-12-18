import ZSchema from 'z-schema';

export type JsonSchemaValidationResult = {
  valid: boolean;
  parseError?: string;
  details: { message: string; path: string }[];
};

const validator = ZSchema.create({ safe: true });

function normalizeErrorPath(path: string | Array<string | number> | undefined): string {
  if (!path) {
    return '#/';
  }
  if (Array.isArray(path)) {
    return '#/' + path.map(String).join('/');
  }
  return path;
}

export function validateJsonSchema(value: string, schema: Record<string, any>): JsonSchemaValidationResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(value);
  } catch (e: any) {
    return { valid: false, parseError: e.message, details: [] };
  }

  const result = validator.validate(parsed, schema);
  if (result.valid) {
    return { valid: true, details: [] };
  }
  return {
    valid: false,
    details: (result.err?.details || []).map(d => ({ message: d.message, path: normalizeErrorPath(d.path) })),
  };
}
