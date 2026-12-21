import { linter, type Diagnostic } from '@codemirror/lint';
import { syntaxTree } from '@codemirror/language';
import { EditorState, type Extension } from '@codemirror/state';
import type { SyntaxNode } from '@lezer/common';
import type { JsonSchemaValidationResult } from './jsonSchemaValidation';

function decodePointerSegment(segment: string): string {
  return segment.replace(/~1/g, '/').replace(/~0/g, '~');
}

function parseJsonPointer(pointer: string): string[] {
  if (!pointer || pointer === '#' || pointer === '#/') {
    return [];
  }
  const normalized = pointer.startsWith('#/') ? pointer.slice(2)
    : pointer.startsWith('#') ? pointer.slice(1)
      : pointer.startsWith('/') ? pointer.slice(1)
        : pointer;
  if (!normalized) {
    return [];
  }
  return normalized.split('/').map(decodePointerSegment);
}

function isValueNode(node: SyntaxNode): boolean {
  return !['{', '}', '[', ']', ':', ',', 'Property', 'PropertyName', 'JsonText'].includes(node.name);
}

function findObjectProperty(objectNode: SyntaxNode, key: string, state: EditorState): SyntaxNode|null {
  for (let child = objectNode.firstChild; child; child = child.nextSibling) {
    if (child.name !== 'Property') {
      continue;
    }
    const nameNode = child.getChild('PropertyName');
    if (!nameNode) {
      continue;
    }
    const name = state.doc.sliceString(nameNode.from, nameNode.to);
    const unquoted = name.length >= 2 && name.startsWith('"') ? JSON.parse(name) : name;
    if (unquoted === key) {
      return child;
    }
  }
  return null;
}

function findArrayItem(arrayNode: SyntaxNode, index: number): SyntaxNode|null {
  let i = 0;
  for (let child = arrayNode.firstChild; child; child = child.nextSibling) {
    if (!isValueNode(child)) {
      continue;
    }
    if (i === index) {
      return child;
    }
    i += 1;
  }
  return null;
}

function findJsonPointerRange(state: EditorState, pointer: string): { from: number; to: number } {
  const fallback = { from: 0, to: Math.min(1, state.doc.length) };
  const parts = parseJsonPointer(pointer);
  let node: SyntaxNode|null = syntaxTree(state).topNode;

  // Unwrap JsonText root
  if (node?.name === 'JsonText' && node.firstChild) {
    node = node.firstChild;
  }

  if (parts.length === 0) {
    return node ? { from: node.from, to: node.to } : fallback;
  }

  for (const part of parts) {
    if (!node) {
      return fallback;
    }
    if (node.name === 'Object') {
      const property = findObjectProperty(node, part, state);
      if (!property) {
        return { from: node.from, to: node.to };
      }
      // Prefer value node of the property
      let value: SyntaxNode|null = null;
      for (let child = property.firstChild; child; child = child.nextSibling) {
        if (isValueNode(child)) {
          value = child;
        }
      }
      node = value || property;
    } else if (node.name === 'Array') {
      const index = Number(part);
      if (!Number.isInteger(index) || index < 0) {
        return { from: node.from, to: node.to };
      }
      const item = findArrayItem(node, index);
      if (!item) {
        return { from: node.from, to: node.to };
      }
      node = item;
    } else {
      return { from: node.from, to: node.to };
    }
  }

  return node ? { from: node.from, to: node.to } : fallback;
}

function formatSchemaMessage(detailMessage?: string): string {
  return detailMessage
    ? `JSON schema: ${detailMessage}`
    : 'Does not match JSON schema';
}

export function jsonSchemaLinter(
  validate: (text: string) => Promise<JsonSchemaValidationResult|null>|JsonSchemaValidationResult|null,
): Extension {
  return linter(async (view) => {
    const state = view.state;
    const text = state.doc.toString();
    if (!text) {
      return [];
    }

    let result: JsonSchemaValidationResult|null;
    try {
      result = await validate(text);
    } catch (e: any) {
      return [{
        ...findJsonPointerRange(state, '#/'),
        severity: 'error',
        message: e?.message || 'JSON schema validation failed',
      } satisfies Diagnostic];
    }
    // Invalid JSON is reported by the JSON parse linter
    if (!result || result.valid || result.parseError !== undefined) {
      return [];
    }

    if (result.details.length === 0) {
      return [{
        ...findJsonPointerRange(state, '#/'),
        severity: 'error',
        message: formatSchemaMessage(),
      } satisfies Diagnostic];
    }

    return result.details.map(detail => ({
      ...findJsonPointerRange(state, detail.path),
      severity: 'error' as const,
      message: formatSchemaMessage(detail.message),
    } satisfies Diagnostic));
  }, { delay: 2000 });
}
