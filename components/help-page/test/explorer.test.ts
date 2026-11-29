import { describe, expect, it } from 'vitest';
import { buildRequest, explorableOperation } from '../src/index.ts';
import type { ApiDocument } from '../src/index.ts';
import { SAMPLE_DOCUMENT } from '../sample/sample.ts';

const doc = SAMPLE_DOCUMENT;
const ALL = ['listNotes', 'createNote', 'getNote', 'deleteNote', 'exportAll', 'getTag'];
const ID = '11111111-1111-4111-8111-111111111111';

describe('explorer rules', () => {
  it('EX1 only a listed operation can be run', () => {
    expect(explorableOperation(doc, 'listNotes', [])).toBeNull();
    expect(explorableOperation(doc, 'exportAll', ['listNotes'])).toBeNull();
    expect(buildRequest(doc, 'listNotes', [], {})).toBeNull();
    expect(buildRequest(doc, 'unknown', ['unknown'], {})).toBeNull();
  });

  it('EX2 a listed operation that is not a GET is still refused', () => {
    for (const id of ['createNote', 'deleteNote']) {
      expect(explorableOperation(doc, id, ALL), id).toBeNull();
      expect(buildRequest(doc, id, ALL, { noteId: ID }), id).toBeNull();
    }
    for (const method of ['post', 'put', 'patch', 'delete']) {
      const odd: ApiDocument = { paths: { '/x': { [method]: { operationId: 'x' } } } };
      expect(buildRequest(odd, 'x', ['x'], {}), method).toBeNull();
    }
  });

  it('EX3 a GET with a body, an ambiguous id, or a header or cookie parameter is refused', () => {
    const body: ApiDocument = { paths: { '/x': { get: { operationId: 'x', requestBody: {} } } } };
    const twice: ApiDocument = { paths: { '/x': { get: { operationId: 'x' } }, '/y': { post: { operationId: 'x' } } } };
    const header: ApiDocument = { paths: { '/x': { get: { operationId: 'x', parameters: [{ name: 'X-Method', in: 'header' }] } } } };
    for (const odd of [body, twice, header]) expect(buildRequest(odd, 'x', ['x'], {})).toBeNull();
  });

  it('EX4 builds the path and query, and encodes every value', () => {
    expect(buildRequest(doc, 'getNote', ALL, { noteId: ` ${ID} ` })).toEqual({ ok: true, request: { method: 'GET', path: `/api/v1/notes/${ID}` } });
    expect(buildRequest(doc, 'listNotes', ALL, { limit: '5' })).toEqual({ ok: true, request: { method: 'GET', path: '/api/v1/notes?limit=5' } });
    expect(buildRequest(doc, 'listNotes', ALL, {})).toEqual({ ok: true, request: { method: 'GET', path: '/api/v1/notes' } });
    expect(buildRequest(doc, 'getTag', ALL, { tag: 'a/b?c=1#d %2e $&' })).toEqual({
      ok: true,
      request: { method: 'GET', path: '/api/v1/tags/a%2Fb%3Fc%3D1%23d%20%252e%20%24%26' },
    });
  });

  it('EX5 values that would change the address, or do not fit the schema, are refused', () => {
    for (const tag of ['', '  ', '.', '..']) expect(buildRequest(doc, 'getTag', ALL, { tag }), tag).toEqual({ ok: false, invalid: ['tag'] });
    expect(buildRequest(doc, 'getTag', ALL, {})).toEqual({ ok: false, invalid: ['tag'] });
    expect(buildRequest(doc, 'getNote', ALL, { noteId: 'abc' })).toEqual({ ok: false, invalid: ['noteId'] });
    for (const limit of ['0', '1.5', 'x']) expect(buildRequest(doc, 'listNotes', ALL, { limit }), limit).toEqual({ ok: false, invalid: ['limit'] });
  });

  it('EX7 a pattern that cannot be read refuses the value', () => {
    const odd: ApiDocument = { paths: { '/x/{y}': { get: { operationId: 'x', parameters: [{ name: 'y', in: 'path', schema: { pattern: '(' } }] } } } };
    expect(buildRequest(odd, 'x', ['x'], { y: '1' })).toEqual({ ok: false, invalid: ['y'] });
  });

  it('EX6 only a path on this site is ever built', () => {
    for (const url of ['https://elsewhere.example', '//elsewhere.example', 'api', '/\\elsewhere.example']) {
      const odd: ApiDocument = { servers: [{ url }], paths: { '/x': { get: { operationId: 'x' } } } };
      expect(buildRequest(odd, 'x', ['x'], {}), url).toBeNull();
    }
    const unfilled: ApiDocument = { paths: { '/x/{y}': { get: { operationId: 'x' } } } };
    expect(buildRequest(unfilled, 'x', ['x'], { y: '1' })).toBeNull();
  });
});
