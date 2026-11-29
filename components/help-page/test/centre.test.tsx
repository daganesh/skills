// @vitest-environment jsdom
import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { HelpNavNode } from '../src/index.ts';
import { NOTE_ID, renderHelp } from './helpers.tsx';
import { SAMPLE_DOCUMENT } from '../sample/sample.ts';

const tree = () => screen.getByRole('navigation', { name: 'Help topics' });
const aside = () => screen.queryByRole('complementary', { name: 'Examples' });
const main = () => screen.getByRole('heading', { level: 1 }).parentElement as HTMLElement;
const h1 = async (name: string) => screen.findByRole('heading', { level: 1, name });

describe('help centre: browsing', () => {
  it('HC1 the first page lists the branches and their pages, with no third column', async () => {
    renderHelp();
    await h1('Help');
    const links = within(main()).getAllByRole('link').map((a) => a.getAttribute('href'));
    expect(links).toEqual(['/help/guides', '/help/guides/first', '/help/guides/second', '/help/api']);
    expect(aside()).toBeNull();
  });

  it('HC2 the tree drills down: branches open and close, and the current page is marked', async () => {
    renderHelp();
    const group = await within(tree()).findByRole('button', { name: 'Show pages in Notes' });
    expect(group.getAttribute('aria-expanded')).toBe('false');
    expect(within(tree()).queryByRole('link', { name: 'Get a note' })).toBeNull();
    fireEvent.click(group);
    fireEvent.click(within(tree()).getByRole('link', { name: 'Get a note' }));
    await h1('Get a note');
    expect(within(tree()).getByRole('link', { name: 'Get a note' }).getAttribute('aria-current')).toBe('page');
    expect(within(tree()).getAllByRole('link').filter((a) => a.hasAttribute('aria-current'))).toHaveLength(1);
    fireEvent.click(within(tree()).getByRole('button', { name: 'Hide pages in Notes' }));
    expect(within(tree()).queryByRole('link', { name: 'Get a note' })).toBeNull();
  });

  it('HC3 every page has its own address, and a deep link opens it', async () => {
    renderHelp('api/notes/getNote');
    await h1('Get a note');
    expect(within(tree()).getByRole('link', { name: 'Get a note' }).getAttribute('href')).toBe('/help/api/notes/getNote');
  });

  it('HC4 the narrow-screen toggle opens the tree; choosing a page and Escape close it', async () => {
    renderHelp();
    const toggle = await screen.findByRole('button', { name: 'Browse topics' });
    const body = document.getElementById(toggle.getAttribute('aria-controls') ?? '') as HTMLElement;
    expect(body.dataset['open']).toBe('false');
    fireEvent.click(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('true');
    expect(body.dataset['open']).toBe('true');
    fireEvent.click(within(body).getByRole('link', { name: 'Second page' }));
    await h1('Second page');
    expect(body.dataset['open']).toBe('false');
    fireEvent.click(toggle);
    fireEvent.keyDown(within(body).getByRole('link', { name: 'Second page' }), { key: 'Escape' });
    expect(body.dataset['open']).toBe('false');
    expect(document.activeElement).toBe(toggle);
  });

  it('HC5 a new page moves focus to its title', async () => {
    renderHelp();
    await h1('Help');
    expect(document.activeElement).toBe(document.body);
    fireEvent.click(within(main()).getByRole('link', { name: /Second page/ }));
    const title = await h1('Second page');
    await waitFor(() => expect(document.activeElement).toBe(title));
  });

  it('HC6 an unknown address says so and leads back', async () => {
    renderHelp('guides/nothing');
    await h1('Help page not found');
    expect(screen.getByRole('link', { name: 'Go to the help home page' }).getAttribute('href')).toBe('/help');
  });

  it('HC7 a document that cannot be loaded can be tried again; guides do not depend on it', async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue(SAMPLE_DOCUMENT);
    renderHelp('api', { loadDocument: load });
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
    await h1('API Reference');
    expect(await within(main()).findByRole('heading', { level: 2, name: 'Notes' })).toBeTruthy();
    expect(load).toHaveBeenCalledTimes(2);
  });

  it('HC8 a page that cannot be loaded offers to try again', async () => {
    const markdown = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue('Back again.');
    const nav: HelpNavNode[] = [{ slug: 'one', title: 'One', markdown }];
    renderHelp('one', { nav });
    fireEvent.click(await screen.findByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Back again.')).toBeTruthy();
  });
});

describe('help centre: guides', () => {
  it('HC10 renders Markdown under the navigation title, without hidden parts', async () => {
    renderHelp('guides/first');
    await screen.findByRole('heading', { level: 2, name: 'Limits' });
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('First steps');
    expect(screen.queryByText(/Ignored title|Internal remark|help:hide/)).toBeNull();
    expect(screen.getByRole('table')).toBeTruthy();
    expect(main().querySelector('pre')?.textContent).toBe('curl -s https://example.com/api/v1/notes');
    expect(main().querySelector('pre')?.tabIndex).toBe(0);
    expect(aside()).toBeNull();
  });

  it('HC11 raw HTML is shown as text and unsafe links are not links', async () => {
    renderHelp('guides/first');
    await screen.findByRole('heading', { level: 2, name: 'Limits' });
    expect(main().querySelector('img')).toBeNull();
    expect(main().textContent).toContain('<img src=x onerror=alert(1)>');
    expect(main().textContent).toContain('A bad link, a data link,');
    const hrefs = within(main()).getAllByRole('link').map((a) => a.getAttribute('href'));
    expect(hrefs).toEqual(['/help/guides/second', '#help-limits', 'https://example.com/docs']);
    const external = within(main()).getByRole('link', { name: 'the site' });
    expect([external.getAttribute('target'), external.getAttribute('rel')]).toEqual(['_blank', 'noopener noreferrer']);
  });

  it('HC12 the host resolves its own links, with a note; null shows the text; an unsafe answer is refused', async () => {
    const resolveLink = vi.fn((href: string) =>
      href === 'app:notes' ? { href: '/notes', note: 'make one first' } : href.startsWith('data:') ? { href } : undefined,
    );
    const { navigated } = renderHelp('guides/first', { resolveLink });
    const link = await screen.findByRole('link', { name: 'notes' });
    expect(main().textContent).toContain('notes (make one first)');
    expect(screen.queryByRole('link', { name: 'data link' })).toBeNull();
    fireEvent.click(link);
    expect(navigated).toHaveBeenCalledWith('/notes');
  });

  it('HC13 a page that names operations has their examples beside it', async () => {
    renderHelp('guides/second');
    const column = await screen.findByRole('complementary', { name: 'Examples' });
    expect(within(column).getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['List your notes', 'Create a note']);
    expect(within(column).getAllByRole('button', { name: 'Run request' })).toHaveLength(1);
  });

  it('HC15 a help link cannot leave the site, even mounted at the root', async () => {
    const nav: HelpNavNode[] = [{ slug: 'one', title: 'One', markdown: async () => '[away](help://example.com) and [home](help:one)' }];
    renderHelp('one', { nav, basePath: '' });
    expect((await screen.findAllByRole('link', { name: 'home' }))[0]?.getAttribute('href')).toBe('/one');
    expect(screen.queryByRole('link', { name: 'away' })).toBeNull();
  });

  it('HC14 an address with an anchor moves to that heading', async () => {
    const scrolled: string[] = [];
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this.id);
    };
    renderHelp('guides/first#limits');
    const target = await screen.findByRole('heading', { level: 2, name: 'Limits' });
    await waitFor(() => expect(document.activeElement).toBe(target));
    expect(scrolled).toEqual(['help-limits']);
  });
});

describe('help centre: API reference', () => {
  it('HC20 operations are listed by tag with what agents may do', async () => {
    renderHelp('api');
    const links = await within(await h1('API Reference').then(() => main())).findAllByRole('link', { name: /Agents?:|No agent/ });
    expect(links.map((a) => a.textContent)).toEqual([
      'List your notesGET /notesAgent: read',
      'Create a notePOST /notesAgent: write',
      'Get a noteGET /notes/{noteId}Agent: read',
      'Delete a noteDELETE /notes/{noteId}No agent access',
      'Export everythingGET /exportNo agent access',
      'Get a tagGET /tags/{tag}No agent access',
    ]);
    expect(aside()).toBeNull();
  });

  it('HC21 an operation page shows its rules, fields and, beside them, examples', async () => {
    renderHelp('api/notes/createNote');
    await h1('Create a note');
    const rules = within(main()).getAllByRole('list')[0] as HTMLElement;
    expect([...rules.querySelectorAll('li')].map((li) => li.textContent)).toEqual([
      'Needs a signed-in user.',
      'An agent may call this with write permission.',
      'An agent cannot send: secretToken.',
      'MCP tool: create_note',
    ]);
    expect(within(main()).getByText('A new note.')).toBeTruthy();
    expect(within(main()).getAllByRole('row').map((row) => row.textContent)).toContain('titlestringYesLength 0 to 80');
    const code = (aside() as HTMLElement).querySelectorAll('pre');
    expect(code[0]?.textContent).toBe(
      'curl -s -X POST "https://example.com/api/v1/notes" \\\n  -H "Authorization: Bearer $TOKEN" \\\n' +
        '  -H "Content-Type: application/json" \\\n  -d \'{"title":"<title>"}\'',
    );
    expect(code[1]?.textContent).toBe('{\n  "title": "<title>"\n}');
  });

  it('HC22 a write has examples and no run button', async () => {
    for (const path of ['api/notes/createNote', 'api/notes/deleteNote']) {
      const view = renderHelp(path);
      await screen.findByRole('complementary', { name: 'Examples' });
      expect(screen.queryByRole('button', { name: 'Run request' })).toBeNull();
      expect(screen.getByText('This request changes something, so it cannot be run here.')).toBeTruthy();
      view.unmount();
    }
  });

  it('HC23 a GET that is not on the host’s list has no run button; without an explorer nothing is said', async () => {
    const view = renderHelp('api/account/exportAll');
    await screen.findByRole('complementary', { name: 'Examples' });
    expect(screen.queryByRole('button', { name: 'Run request' })).toBeNull();
    expect(screen.getByText('This request cannot be run here.')).toBeTruthy();
    view.unmount();
    renderHelp('api/notes/listNotes', { explorer: undefined });
    await screen.findByRole('complementary', { name: 'Examples' });
    expect(screen.queryByRole('button', { name: 'Run request' })).toBeNull();
    expect(screen.queryByText('This request cannot be run here.')).toBeNull();
  });

  it('HC24 the explorer sends one GET and shows the answer as text', async () => {
    const hostile = '{"title":"<img src=x onerror=alert(1)><script>x</script>"}';
    const { send } = renderHelp('api/notes/getNote', {}, { status: 200, body: hostile });
    const field = await screen.findByLabelText('noteId');
    fireEvent.change(field, { target: { value: NOTE_ID } });
    fireEvent.click(screen.getByRole('button', { name: 'Run request' }));
    await screen.findByText('Status 200');
    expect(send.mock.calls).toEqual([[{ method: 'GET', path: `/api/v1/notes/${NOTE_ID}` }]]);
    const output = screen.getByLabelText('Response');
    expect(output.textContent).toContain('<img src=x onerror=alert(1)><script>x</script>');
    expect(document.querySelector('.help img, .help script')).toBeNull();
  });

  it('HC25 an invalid value is not sent, and the field says why', async () => {
    const { send } = renderHelp('api/notes/getNote');
    fireEvent.change(await screen.findByLabelText('noteId'), { target: { value: '../export' } });
    fireEvent.click(screen.getByRole('button', { name: 'Run request' }));
    expect((await screen.findByRole('alert')).textContent).toBe('Enter a valid value.');
    expect(screen.getByLabelText(/noteId/).getAttribute('aria-invalid')).toBe('true');
    expect(send).not.toHaveBeenCalled();
  });

  it('HC26 fields start with the host’s values; a failed request says so; long answers are cut', async () => {
    const send = vi.fn().mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ status: 500, body: 'x'.repeat(30_000) });
    renderHelp('api/notes/getNote', { explorer: { allow: ['getNote'], send, initialValues: { noteId: NOTE_ID } } });
    expect(((await screen.findByLabelText('noteId')) as HTMLInputElement).value).toBe(NOTE_ID);
    fireEvent.click(screen.getByRole('button', { name: 'Run request' }));
    await screen.findByText('The request could not be sent.');
    fireEvent.click(screen.getByRole('button', { name: 'Run request' }));
    await screen.findByText('Status 500');
    expect(screen.getByLabelText('Response').textContent).toBe(`${'x'.repeat(20_000)}\n… (cut short)`);
  });

  it('HC27 the tools page lists every MCP tool with its inputs and a link to the operation', async () => {
    renderHelp('api/mcp-tools');
    await h1('MCP tools');
    await screen.findByRole('heading', { level: 2, name: 'create_note' });
    expect(within(main()).getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual(['list_notes', 'create_note']);
    expect(within(main()).getByRole('link', { name: 'Reference: Create a note' }).getAttribute('href')).toBe('/help/api/notes/createNote');
    expect(aside()).toBeNull();
  });
});
