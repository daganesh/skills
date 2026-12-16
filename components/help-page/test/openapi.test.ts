import { describe, expect, it } from 'vitest';
import { bodyExamples, fieldsOf, listOperations, requestExample, sample } from '../src/openapi.ts';
import { ENGLISH_HELP_STRINGS as s } from '../src/strings.en.ts';
import type { JsonSchema } from '../src/index.ts';
import { SAMPLE_DOCUMENT as doc } from '../sample/sample.ts';

const entry = (id: string) => listOperations(doc).find((candidate) => candidate.id === id)!;

describe('reading the OpenAPI document', () => {
  it('OA1 lists fields with nested names, types and rules; a schema inside itself ends', () => {
    expect(fieldsOf(doc, { $ref: '#/components/schemas/Note' }, s).map((f) => [f.name, f.type, f.required, f.rules])).toEqual([
      ['id', 'string', true, ['Format: uuid']],
      ['title', 'string', true, ['Length 1 to 80']],
      ['link', 'string or null', false, ['Pattern: ^https?://']],
      ['parent', 'Note or null', false, []],
      ['labels', 'list of Label', false, ['0 to 5 items']],
      ['labels[].name', 'string', true, []],
      ['labels[].colour', 'string', false, ['One of: a, b']],
    ]);
  });

  it('OA2 variants give one row per name, required only when every variant requires it', () => {
    const schema: JsonSchema = {
      oneOf: [
        { type: 'object', required: ['how'], properties: { how: { const: 'a' } } },
        { type: 'object', required: ['how', 'why'], properties: { how: { const: 'b' }, why: { type: 'string' } } },
      ],
    };
    expect(fieldsOf(doc, schema, s).map((f) => [f.name, f.type, f.required])).toEqual([
      ['how', '"a" or "b"', true],
      ['why', 'string', false],
    ]);
  });

  it('OA3 examples hold required properties, or the first when none is, and end on recursion', () => {
    expect(sample(doc, { $ref: '#/components/schemas/Note' })).toEqual({ id: '00000000-0000-4000-8000-000000000000', title: '<title>' });
    expect(sample(doc, { type: 'object', properties: { done: { type: 'boolean' }, other: { type: 'string' } } })).toEqual({ done: true });
    expect(sample(doc, { type: 'object', additionalProperties: { type: 'integer' } })).toEqual({ '<key>': 1 });
    const self = { components: { schemas: { Tree: { type: 'array', items: { $ref: '#/components/schemas/Tree' } } } }, paths: {} };
    expect(JSON.stringify(sample(self, { $ref: '#/components/schemas/Tree' })).length).toBeLessThan(40);
    expect(bodyExamples(doc, entry('createNote'))).toEqual([{ title: '<title>' }]);
  });

  it('OA4 an example request: curl for agents and public operations, a request line otherwise', () => {
    expect(requestExample(doc, entry('getNote'), 'https://example.com')).toEqual({
      text: 'curl -s "https://example.com/api/v1/notes/$NOTE_ID" \\\n  -H "Authorization: Bearer $TOKEN"',
      session: false,
    });
    expect(requestExample(doc, entry('getTag'), 'https://example.com').text).toBe('curl -s "https://example.com/api/v1/tags/$TAG"');
    expect(requestExample(doc, entry('deleteNote'), 'https://example.com')).toEqual({ text: 'DELETE /api/v1/notes/{noteId}', session: true });
  });
});
