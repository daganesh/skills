// Generic sample content for the help component's own tests: a small "Notes" service. Nothing here is from an app.
import type { ApiDocument, HelpNavNode } from '../src/index.ts';

export const SAMPLE_DOCUMENT: ApiDocument = {
  servers: [{ url: '/api/v1' }],
  tags: [{ name: 'Notes' }, { name: 'Account' }],
  paths: {
    '/notes': {
      get: {
        operationId: 'listNotes',
        summary: 'List your notes.',
        tags: ['Notes'],
        'x-auth': 'session',
        parameters: [{ name: 'limit', in: 'query', required: false, schema: { type: 'integer', minimum: 1 } }],
        responses: {
          '200': { description: 'Success', content: { 'application/json': { schema: { $ref: '#/components/schemas/NoteList' } } } },
          default: { $ref: '#/components/responses/Error' },
        },
        'x-agent': { access: 'read', scope: 'list' },
        'x-mcp-tool': { name: 'list_notes', title: 'List notes', description: 'List the notes.', inputSchema: { type: 'object', properties: {} } },
      },
      post: {
        operationId: 'createNote',
        summary: 'Create a note.',
        tags: ['Notes'],
        'x-auth': 'session',
        requestBody: { content: { 'application/json': { schema: { $ref: '#/components/schemas/CreateNote' } } } },
        responses: {
          '201': { description: 'Success', content: { 'application/json': { schema: { $ref: '#/components/schemas/Note' } } } },
        },
        'x-agent': { access: 'write', scope: 'list', omit: ['secretToken'] },
        'x-mcp-tool': {
          name: 'create_note',
          description: 'Create a note.',
          inputSchema: { type: 'object', required: ['title'], properties: { title: { type: 'string', maxLength: 80 } } },
        },
      },
    },
    '/notes/{noteId}': {
      get: {
        operationId: 'getNote',
        summary: 'Get a note.',
        tags: ['Notes'],
        'x-auth': 'session',
        parameters: [{ name: 'noteId', in: 'path', required: true, schema: { type: 'string', format: 'uuid' } }],
        responses: {
          '200': { description: 'Success', content: { 'application/json': { schema: { $ref: '#/components/schemas/Note' } } } },
        },
        'x-agent': { access: 'read', scope: 'item' },
      },
      delete: {
        operationId: 'deleteNote',
        summary: 'Delete a note.',
        tags: ['Notes'],
        'x-auth': 'session',
        parameters: [{ name: 'noteId', in: 'path', required: true, schema: { type: 'string', format: 'uuid' } }],
        responses: { '204': { description: 'No content' } },
      },
    },
    '/export': {
      get: { operationId: 'exportAll', summary: 'Export everything.', tags: ['Account'], 'x-auth': 'session', responses: {} },
    },
    '/tags/{tag}': {
      get: {
        operationId: 'getTag',
        summary: 'Get a tag.',
        tags: ['Account'],
        security: [],
        parameters: [{ name: 'tag', in: 'path', required: true, schema: { type: 'string' } }],
        responses: {},
      },
    },
  },
  components: {
    schemas: {
      Note: {
        type: 'object',
        required: ['id', 'title'],
        properties: {
          id: { type: 'string', format: 'uuid' },
          title: { type: 'string', minLength: 1, maxLength: 80, description: 'Shown in lists.' },
          link: { type: ['string', 'null'], pattern: '^https?://' },
          parent: { oneOf: [{ $ref: '#/components/schemas/Note' }, { type: 'null' }] },
          labels: { type: 'array', items: { $ref: '#/components/schemas/Label' }, maxItems: 5 },
        },
      },
      Label: { type: 'object', required: ['name'], properties: { name: { type: 'string' }, colour: { type: 'string', enum: ['a', 'b'] } } },
      NoteList: { type: 'object', required: ['notes'], properties: { notes: { type: 'array', items: { $ref: '#/components/schemas/Note' } } } },
      CreateNote: {
        type: 'object',
        required: ['title'],
        description: 'A new note.',
        properties: { title: { type: 'string', maxLength: 80 }, secretToken: { type: 'string' } },
      },
    },
    responses: { Error: { description: 'Error' } },
  },
};

export const SAMPLE_GUIDE = `# Ignored title

Read [the next page](help:guides/second), jump to [Limits](#limits) or see [the site](https://example.com/docs).
<!-- help:hide -->Internal remark.<!-- help:end -->

## Limits

| Plan | Notes |
|---|---:|
| Free | \`10\` |

\`\`\`sh
curl -s https://example.com/api/v1/notes
\`\`\`

A [bad link](javascript:alert(1)), a [data link](data:text/html,x), your [notes](app:notes) and <img src=x onerror=alert(1)>.
`;

export const SAMPLE_NAV: readonly HelpNavNode[] = [
  {
    slug: 'guides',
    title: 'Guides',
    children: [
      { slug: 'first', title: 'First steps', summary: 'Start here.', markdown: async () => SAMPLE_GUIDE },
      { slug: 'second', title: 'Second page', markdown: async () => 'The second page.', operations: ['listNotes', 'createNote'] },
    ],
  },
  { slug: 'api', title: 'API Reference', api: true },
];
