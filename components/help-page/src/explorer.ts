// The only place a live request is built. Everything is refused unless it is a `GET` operation of the document, on the
// host's list, with no request body, and every parameter value fits its schema.
import { deref, listOperations, serverUrl } from './openapi.ts';
import type { OperationEntry } from './openapi.ts';
import type { ApiDocument, HelpRequest, JsonSchema } from './types.ts';

export function explorableOperation(doc: ApiDocument, operationId: string, allow: readonly string[]): OperationEntry | null {
  if (!allow.includes(operationId)) return null;
  const found = listOperations(doc).filter((entry) => entry.id === operationId);
  const [entry] = found;
  if (found.length !== 1 || entry === undefined) return null;
  const readOnly = entry.method === 'GET' && entry.operation.requestBody === undefined;
  const supported = (entry.operation.parameters ?? []).every((p) => p.in === 'path' || p.in === 'query');
  return readOnly && supported ? entry : null;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function fits(doc: ApiDocument, schema: JsonSchema, value: string): boolean {
  const target = deref(doc, schema).schema;
  // `.` and `..` survive encoding and would change which address is asked.
  if (value === '.' || value === '..') return false;
  if (target.enum !== undefined && !target.enum.map(String).includes(value)) return false;
  if (target.format === 'uuid' && !UUID.test(value)) return false;
  if (target.type === 'integer' && !(/^-?\d+$/.test(value) && Number(value) >= (target.minimum ?? -Infinity))) return false;
  if (value.length < (target.minLength ?? 0) || value.length > (target.maxLength ?? Infinity)) return false;
  return target.pattern === undefined || matches(target.pattern, value);
}

/** A pattern this browser cannot read refuses the value. */
function matches(pattern: string, value: string): boolean {
  try {
    return new RegExp(pattern).test(value);
  } catch {
    return false;
  }
}

export type ExplorerRequest =
  | { readonly ok: true; readonly request: HelpRequest }
  | { readonly ok: false; readonly invalid: readonly string[] };

/** Null when the operation may not be run at all; `invalid` names the parameters to correct. */
export function buildRequest(
  doc: ApiDocument,
  operationId: string,
  allow: readonly string[],
  values: Readonly<Record<string, string>>,
): ExplorerRequest | null {
  const entry = explorableOperation(doc, operationId, allow);
  if (entry === null) return null;
  const invalid: string[] = [];
  const query = new URLSearchParams();
  let path = entry.path;
  for (const parameter of entry.operation.parameters ?? []) {
    const value = (Object.hasOwn(values, parameter.name) ? (values[parameter.name] ?? '') : '').trim();
    if (value === '') {
      if (parameter.in === 'path' || parameter.required === true) invalid.push(parameter.name);
    } else if (!fits(doc, parameter.schema ?? {}, value)) invalid.push(parameter.name);
    else if (parameter.in === 'path') path = path.replace(`{${parameter.name}}`, () => encodeURIComponent(value));
    else query.append(parameter.name, value);
  }
  if (invalid.length > 0) return { ok: false, invalid };
  const full = serverUrl(doc) + path + (query.size > 0 ? `?${query.toString()}` : '');
  // A path on this site, with every placeholder filled; anything else is not run.
  if (!full.startsWith('/') || full.startsWith('//') || /[{}\\]/.test(full)) return null;
  return { ok: true, request: { method: 'GET', path: full } };
}
