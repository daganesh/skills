// Reading the OpenAPI document: the operations, their fields and rules, and example values made from the schemas.
import type { ApiDocument, ApiOperation, ApiResponse, JsonSchema } from './types.ts';
import { fill } from './strings.ts';
import type { HelpStrings } from './strings.ts';

export interface OperationEntry {
  readonly id: string;
  readonly method: string; // upper case
  readonly path: string;
  readonly tag: string;
  readonly operation: ApiOperation;
}

const METHODS = ['get', 'put', 'post', 'patch', 'delete'];
const REF_NAME = /[^/]+$/;
const FIELD_DEPTH = 3; // how deep nested fields are listed
const SAMPLE_DEPTH = 7;

export function listOperations(doc: ApiDocument): OperationEntry[] {
  return Object.entries(doc.paths).flatMap(([path, item]) =>
    METHODS.flatMap((method) => {
      const operation = item[method];
      if (operation === undefined) return [];
      return [{ id: operation.operationId, method: method.toUpperCase(), path, tag: operation.tags?.[0] ?? '', operation }];
    }),
  );
}

export const serverUrl = (doc: ApiDocument): string => (doc.servers?.[0]?.url ?? '').replace(/\/$/, '');
export const titleOf = (entry: OperationEntry): string => (entry.operation.summary ?? entry.id).replace(/\.$/, '');
export const authOf = (operation: ApiOperation): string =>
  operation['x-auth'] ?? (operation.security?.length === 0 ? 'public' : 'session');

const refName = (ref: string): string => REF_NAME.exec(ref)?.[0] ?? ref;

/** The schema a reference points to (following chains); the name is the last reference followed. */
export function deref(doc: ApiDocument, schema: JsonSchema): { schema: JsonSchema; name: string | null } {
  let current = schema;
  let name: string | null = null;
  for (let hops = 0; current.$ref !== undefined && hops < SAMPLE_DEPTH; hops += 1) {
    name = refName(current.$ref);
    current = doc.components?.schemas?.[name] ?? {};
  }
  return { schema: current, name };
}

export function resolveResponse(doc: ApiDocument, response: ApiResponse): ApiResponse {
  return response.$ref === undefined ? response : (doc.components?.responses?.[refName(response.$ref)] ?? response);
}

const typesOf = (schema: JsonSchema): readonly string[] =>
  schema.type === undefined ? [] : typeof schema.type === 'string' ? [schema.type] : schema.type;

export function typeLabel(doc: ApiDocument, schema: JsonSchema, s: HelpStrings, depth = 0): string {
  if (schema.$ref !== undefined) {
    const target = deref(doc, schema).schema;
    // A named object keeps its name; a named list of values or a choice is written out.
    return target.properties !== undefined || depth >= FIELD_DEPTH ? refName(schema.$ref) : typeLabel(doc, target, s, depth + 1);
  }
  if (schema.const !== undefined) return JSON.stringify(schema.const);
  const choice = schema.oneOf ?? schema.anyOf;
  if (choice !== undefined) return [...new Set(choice.map((member) => typeLabel(doc, member, s, depth + 1)))].join(s.typeOr);
  if (schema.allOf !== undefined) return schema.allOf.map((member) => typeLabel(doc, member, s, depth + 1)).join(' + ');
  const types = typesOf(schema);
  if (types.length === 0) return schema.enum === undefined ? 'any' : 'string';
  return types
    .map((type) => {
      if (type === 'array') return fill(s.typeList, { type: typeLabel(doc, schema.items ?? {}, s, depth + 1) });
      if (type === 'object' && typeof schema.additionalProperties === 'object') {
        return fill(s.typeMap, { type: typeLabel(doc, schema.additionalProperties, s, depth + 1) });
      }
      return type;
    })
    .join(s.typeOr);
}

/** The rules a value must follow, in words. A reference or a nullable choice shows the rules of what it points to. */
export function rulesOf(doc: ApiDocument, schema: JsonSchema, s: HelpStrings): string[] {
  const target = deref(doc, schema).schema;
  const options = (target.oneOf ?? []).filter((member) => member.type !== 'null');
  if (options.length === 1 && options[0] !== undefined) return rulesOf(doc, options[0], s);
  const rules: string[] = [];
  const both = (template: string, min: number | undefined, max: number | undefined): void => {
    if (min !== undefined || max !== undefined) rules.push(fill(template, { min: min ?? 0, max: max ?? '∞' }));
  };
  if (target.enum !== undefined) rules.push(fill(s.allowedValues, { values: target.enum.map(String).join(', ') }));
  if (target.format !== undefined) rules.push(fill(s.format, { value: target.format }));
  if (target.pattern !== undefined) rules.push(fill(s.pattern, { value: target.pattern }));
  both(s.length, target.minLength, target.maxLength);
  both(s.range, target.minimum, target.maximum);
  both(s.itemCount, target.minItems, target.maxItems);
  return rules;
}

export interface Field {
  readonly name: string;
  readonly type: string;
  readonly required: boolean;
  readonly rules: readonly string[];
  readonly description: string | undefined;
}

/** One row per property, nested ones as `parent.child` and list members as `parent[].child`. */
export function fieldsOf(doc: ApiDocument, schema: JsonSchema, s: HelpStrings, prefix = '', seen: readonly string[] = []): Field[] {
  const { schema: target, name } = deref(doc, schema);
  if (name !== null && seen.includes(name)) return []; // a schema that contains itself is listed once
  const path = name === null ? seen : [...seen, name];
  const choice = (target.oneOf ?? target.anyOf)?.filter((member) => member.type !== 'null');
  const members = choice ?? target.allOf;
  if (members !== undefined) {
    const rows = members.flatMap((member) => fieldsOf(doc, member, s, prefix, path));
    // Variants repeat names: one row each, required only when every variant requires it.
    const merged = new Map<string, Field>();
    for (const row of rows) {
      const known = merged.get(row.name);
      if (known === undefined) {
        const always = choice === undefined || rows.filter((r) => r.name === row.name && r.required).length === members.length;
        merged.set(row.name, { ...row, required: row.required && always });
      } else if (!known.type.split(s.typeOr).includes(row.type)) {
        merged.set(row.name, { ...known, type: `${known.type}${s.typeOr}${row.type}`, rules: [] });
      }
    }
    return [...merged.values()];
  }
  if (target.items !== undefined) return fieldsOf(doc, target.items, s, `${prefix.replace(/\.$/, '')}[].`, path);
  return Object.entries(target.properties ?? {}).flatMap(([key, value]) => {
    const field: Field = {
      name: prefix + key,
      type: typeLabel(doc, value, s),
      required: target.required?.includes(key) === true,
      rules: rulesOf(doc, value, s),
      description: value.description ?? deref(doc, value).schema.description,
    };
    const nested = prefix.split('.').length < FIELD_DEPTH ? fieldsOf(doc, value, s, `${prefix}${key}.`, path) : [];
    return [field, ...nested];
  });
}

const FORMAT_SAMPLES: Readonly<Record<string, string>> = {
  uuid: '00000000-0000-4000-8000-000000000000',
  'date-time': '2026-01-01T00:00:00.000Z',
  date: '2026-01-01',
  email: 'name@example.com',
  uri: 'https://example.com/page',
};

function sampleString(schema: JsonSchema, name: string): string {
  const known = FORMAT_SAMPLES[schema.format ?? ''];
  if (known !== undefined) return known;
  if (schema.pattern?.startsWith('^https') === true || /url$/i.test(name)) return 'https://example.com/page';
  if (/email$/i.test(name)) return 'name@example.com';
  return name === '' ? 'string' : `<${name}>`;
}

/**
 * An example value: required properties (the first one when none is required), the first choice that is not null,
 * one list member. `omit` leaves out top-level properties.
 */
export function sample(doc: ApiDocument, schema: JsonSchema, name = '', depth = 0, omit: readonly string[] = []): unknown {
  const { schema: target } = deref(doc, schema);
  if (target.const !== undefined) return target.const;
  if (target.enum !== undefined) return target.enum[0];
  const choice = target.oneOf ?? target.anyOf;
  if (choice !== undefined) {
    const member = choice.find((option) => option.type !== 'null') ?? choice[0] ?? {};
    return sample(doc, member, name, depth, omit);
  }
  if (target.allOf !== undefined) {
    return Object.assign({}, ...target.allOf.map((member) => sample(doc, member, name, depth, omit))) as unknown;
  }
  const type = typesOf(target).find((t) => t !== 'null') ?? typesOf(target)[0];
  switch (type) {
    case 'string':
      return sampleString(target, name);
    case 'integer':
    case 'number':
      return target.minimum ?? 1;
    case 'boolean':
      return true;
    case 'array':
      return depth >= SAMPLE_DEPTH ? [] : [sample(doc, target.items ?? {}, name, depth + 1)];
    case 'object': {
      if (depth >= SAMPLE_DEPTH) return {};
      const all = Object.keys(target.properties ?? {}).filter((key) => !omit.includes(key));
      const required = all.filter((key) => target.required?.includes(key) === true);
      const keys = required.length > 0 ? required : all.slice(0, 1);
      const out: Record<string, unknown> = {};
      for (const key of keys) out[key] = sample(doc, target.properties?.[key] ?? {}, key, depth + 1);
      if (all.length === 0 && typeof target.additionalProperties === 'object') {
        out['<key>'] = sample(doc, target.additionalProperties, '', depth + 1);
      }
      return out;
    }
    default:
      return type === 'null' ? null : 'value';
  }
}

export const bodySchema = (entry: OperationEntry): JsonSchema | undefined =>
  entry.operation.requestBody?.content?.['application/json']?.schema;

/** One example per variant of the request body; empty without a body. */
export function bodyExamples(doc: ApiDocument, entry: OperationEntry): unknown[] {
  const schema = bodySchema(entry);
  if (schema === undefined) return [];
  const variants = deref(doc, schema).schema.oneOf ?? [schema];
  return variants.map((variant) => sample(doc, variant, '', 0, entry.operation['x-agent']?.omit ?? []));
}

export function successResponse(entry: OperationEntry): { status: string; schema: JsonSchema } | null {
  for (const [status, response] of Object.entries(entry.operation.responses ?? {})) {
    const schema = response.content?.['application/json']?.schema;
    if (status.startsWith('2') && schema !== undefined) return { status, schema };
  }
  return null;
}

const shellVariable = (name: string): string => `$${name.replace(/([a-z0-9])([A-Z])/g, '$1_$2').toUpperCase()}`;
const shellQuote = (text: string): string => `'${text.replaceAll("'", `'\\''`)}'`;

/**
 * The example request: a `curl` command for a public operation or one an agent token may call, otherwise just the
 * request line, because only the signed-in web app sends it.
 */
export function requestExample(doc: ApiDocument, entry: OperationEntry, publicUrl: string): { text: string; session: boolean } {
  const path = serverUrl(doc) + entry.path.replace(/\{(\w+)\}/g, (_, name: string) => shellVariable(name));
  const token = entry.operation['x-agent'] !== undefined;
  if (!token && authOf(entry.operation) !== 'public') {
    return { text: `${entry.method} ${serverUrl(doc)}${entry.path}`, session: true };
  }
  const body = bodyExamples(doc, entry)[0];
  const lines = [`curl -s${entry.method === 'GET' ? '' : ` -X ${entry.method}`} "${publicUrl}${path}"`];
  if (token) lines.push('-H "Authorization: Bearer $TOKEN"');
  if (body !== undefined) lines.push('-H "Content-Type: application/json"', `-d ${shellQuote(JSON.stringify(body))}`);
  return { text: lines.join(' \\\n  '), session: false };
}
