// @vitest-environment jsdom
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { STATUS_REFRESH_TIMEOUT_MS } from '../../src/web/feedback/FeedbackProvider.tsx';
import { ENDPOINT, SHOT, choose, fill, json, openForm, paste, png, setup, submit, type } from './fixtures.tsx';

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const unavailable = async () => json(503, { error: { message: 'secret upstream text' } });
const sent = async () => json(200, { mode: 'direct', imagesFailed: 0 });
const thumbnails = () => screen.queryAllByRole('img', { name: /^Image \d$/ });

describe('feedback entry point', () => {
  it('DL1 is offered only when the server says feedback is set up', async () => {
    const off = setup({ mode: 'off' });
    await waitFor(() => expect(off.gets).toEqual([ENDPOINT]));
    await act(async () => undefined);
    expect(screen.queryByRole('button', { name: 'Open feedback' })).toBeNull();
  });

  it.each([
    ['a network failure', async () => Promise.reject(new TypeError('offline'))],
    ['an error answer', async () => json(500, {})],
    ['an unexpected answer', async () => json(200, { mode: 'maybe' })],
  ])('DL1b stays hidden after %s', async (_name, status) => {
    const view = setup({ status });
    await waitFor(() => expect(view.gets).toHaveLength(1));
    await act(async () => undefined);
    expect(screen.queryByRole('button', { name: 'Open feedback' })).toBeNull();
  });
});

describe('feedback form', () => {
  it('DL2 takes the screenshot before the form is on the page, and previews it', async () => {
    const view = setup();
    await openForm();
    expect(view.capture).toHaveBeenCalledTimes(1);
    expect(view.dialogsAtCapture).toEqual([0]);
    expect(screen.getByRole('img', { name: 'Screenshot preview' }).getAttribute('src')).toBe(SHOT);
  });

  it('DL3 is a named modal dialog: focus starts in the title, Escape closes it and gives focus back', async () => {
    setup();
    const dialog = await openForm();
    expect(dialog.tagName).toBe('DIALOG');
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(dialog.hasAttribute('data-feedback-redact')).toBe(true);
    expect(document.activeElement).toBe(screen.getByLabelText('Title'));
    fireEvent.keyDown(screen.getByLabelText('Title'), { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Open feedback' }));
  });

  it('DL3b the close and cancel buttons close it; a dismissed file picker does not', async () => {
    setup();
    await openForm();
    fireEvent(document.querySelector('input[type="file"]') as Element, new Event('cancel', { bubbles: true }));
    expect(screen.getByRole('dialog')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).toBeNull();
    await openForm();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('DL4 sends a bug with its severity, the screenshot and the system info shown', async () => {
    const view = setup({ config: { systemInfo: () => ({ appVersion: '1.2.3' }) } });
    const dialog = await openForm();
    expect(within(dialog).getByText('appVersion')).toBeTruthy();
    expect(within(dialog).getByText('1.2.3')).toBeTruthy();
    fill();
    fireEvent.change(screen.getByLabelText('Severity'), { target: { value: 'critical' } });
    await submit();
    expect(view.posts).toHaveLength(1);
    const { url, init, body } = view.posts[0] as (typeof view.posts)[number];
    expect(url).toBe(ENDPOINT);
    expect(init.credentials).toBe('same-origin');
    expect(init.headers).toMatchObject({ 'Content-Type': 'application/json' });
    expect(Object.keys(body).sort()).toEqual(['description', 'id', 'screenshot', 'severity', 'systemInfo', 'title', 'type']);
    expect(body).toMatchObject({
      type: 'bug',
      severity: 'critical',
      title: 'Broken',
      description: 'It does not work',
      screenshot: { data: 'c2hvdA==' },
      systemInfo: { appVersion: '1.2.3', page: '/' },
    });
    expect(body['id']).toMatch(UUID);
    expect(Object.keys(body['systemInfo'] as object).sort()).toEqual([
      'appVersion', 'colorScheme', 'language', 'online', 'page', 'pixelRatio', 'time', 'timeZone', 'userAgent', 'viewport',
    ]);
    expect(screen.getByRole('status').textContent).toBe('Sent, thank you');
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('DL4b the system info carries no query string', async () => {
    history.replaceState(null, '', '/page?token=SECRET#frag');
    try {
      const view = setup();
      await openForm();
      fill();
      await submit();
      expect(JSON.stringify(view.posts[0]?.body)).not.toContain('SECRET');
      expect(view.posts[0]?.body['systemInfo']).toMatchObject({ page: '/page' });
    } finally {
      history.replaceState(null, '', '/');
    }
  });

  it('DL5 a removed screenshot and opted-out system info are not sent', async () => {
    const view = setup();
    await openForm();
    fireEvent.click(screen.getByRole('button', { name: 'Remove screenshot' }));
    expect(screen.queryByRole('img', { name: 'Screenshot preview' })).toBeNull();
    expect(screen.getByText('Screenshot removed')).toBeTruthy();
    fireEvent.click(screen.getByLabelText('Include system info'));
    expect(screen.queryByText('See what is sent')).toBeNull();
    fireEvent.click(screen.getByLabelText('Requirement'));
    expect(screen.queryByLabelText('Severity')).toBeNull();
    fill();
    await submit();
    expect(Object.keys(view.posts[0]?.body ?? {}).sort()).toEqual(['description', 'id', 'title', 'type']);
    expect(view.posts[0]?.body['type']).toBe('requirement');
  });

  it('DL6 asks for the title and the description, and marks and focuses what is missing', async () => {
    const view = setup();
    await openForm();
    await submit();
    expect(view.posts).toEqual([]);
    const title = screen.getByLabelText('Title');
    expect(title.getAttribute('aria-invalid')).toBe('true');
    expect(document.activeElement).toBe(title);
    expect(document.getElementById(title.getAttribute('aria-describedby') ?? '')?.textContent).toBe('Title needed');
    type('Title', 'Broken');
    expect(title.getAttribute('aria-invalid')).toBeNull();
    await submit();
    expect(view.posts).toEqual([]);
    expect(document.activeElement).toBe(screen.getByLabelText('Description'));
    expect(screen.getByText('Description needed')).toBeTruthy();
  });

  it('DL7 takes pasted and picked images, previews them, and sends what is kept', async () => {
    const view = setup();
    await openForm();
    expect(await paste([png('a')])).toBe(true);
    await choose([png('b'), png('c')]);
    expect(thumbnails()).toHaveLength(3);
    fireEvent.click(screen.getByRole('button', { name: 'Remove image 2' }));
    expect(thumbnails()).toHaveLength(2);
    fill();
    await submit();
    expect(view.posts[0]?.body['images']).toEqual([{ data: btoa('a') }, { data: btoa('c') }]);
  });

  it('DL7b leaves a text paste to the field', async () => {
    const view = setup();
    await openForm();
    expect(await paste([])).toBe(false);
    expect(await paste([new File(['x'], 'notes.txt', { type: 'text/plain' })])).toBe(false);
    expect(view.prepare).not.toHaveBeenCalled();
  });

  it('DL7c holds at most four images besides the screenshot', async () => {
    const view = setup();
    await openForm();
    await choose([png('a'), png('b'), png('c')]);
    await paste([png('d'), png('e'), png('f')]);
    expect(thumbnails()).toHaveLength(4);
    expect(screen.getByText('At most 4')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Add images' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Remove image 1' }));
    await paste([png('g')]);
    expect(thumbnails()).toHaveLength(4);
    fill();
    await submit();
    expect(view.posts[0]?.body['images']).toHaveLength(4);
  });

  it('DL7d removing an image or the screenshot leaves focus in the form, on a control that stays', async () => {
    setup();
    await openForm();
    await choose([png('a'), png('b'), png('c'), png('d')]);
    const add = screen.getByRole('button', { name: 'Add images' });
    fireEvent.click(screen.getByRole('button', { name: 'Remove image 4' }));
    expect(document.activeElement).toBe(add);
    (screen.getByLabelText('Title') as HTMLInputElement).focus();
    fireEvent.click(screen.getByRole('button', { name: 'Remove screenshot' }));
    expect(document.activeElement).toBe(add);
  });

  it('DL8 says when a file cannot be used, and it takes no place', async () => {
    setup();
    await openForm();
    await choose([new File(['x'], 'a.gif', { type: 'image/gif' })]);
    expect(screen.getByText('Not usable')).toBeTruthy();
    await choose([png('a'), png('b'), png('c'), png('d')]);
    expect(thumbnails()).toHaveLength(4);
  });

  it('DL9 a failure keeps the text and images, hides the server detail, and retries with the same id', async () => {
    const view = setup({ replies: [unavailable, sent] });
    await openForm();
    fill('Kept title', 'Kept description');
    await paste([png('a')]);
    await submit();
    expect(screen.getByText('Not sent')).toBeTruthy();
    expect(document.body.textContent).not.toContain('secret upstream text');
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('Kept title');
    expect((screen.getByLabelText('Description') as HTMLTextAreaElement).value).toBe('Kept description');
    expect(thumbnails()).toHaveLength(1);
    await submit();
    expect(screen.getByRole('status').textContent).toBe('Sent, thank you');
    expect(view.posts[1]?.body['id']).toBe(view.posts[0]?.body['id']);
    // The next report is a new one.
    fireEvent.click(screen.getAllByRole('button', { name: 'Close' })[1] as Element);
    await openForm();
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('');
    fill();
    await submit();
    expect(view.posts[2]?.body['id']).not.toBe(view.posts[0]?.body['id']);
  });

  it('DL10 closing keeps what was typed, with the same id, and takes a new screenshot', async () => {
    const view = setup({ replies: [unavailable, sent] });
    await openForm();
    fill('Half done', 'More to come');
    await submit();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await openForm();
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('Half done');
    expect(view.capture).toHaveBeenCalledTimes(2);
    await submit();
    expect(view.posts[1]?.body['id']).toBe(view.posts[0]?.body['id']);
  });

  it('DL10b a report that arrives after the form was closed is not kept as a draft', async () => {
    let answer: (response: Response) => void = () => undefined;
    setup({ replies: [() => new Promise<Response>((resolve) => (answer = resolve))] });
    await openForm();
    fill();
    await submit();
    expect((screen.getByRole('button', { name: 'Sending' }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    await act(async () => answer(json(200, { mode: 'direct', imagesFailed: 0 })));
    await openForm();
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('');
  });

  it.each<[string, () => Promise<Response>, string]>([
    ['no connection', async () => Promise.reject(new TypeError('offline')), 'No connection'],
    ['too many', async () => json(429, {}, { 'Retry-After': '150' }), 'Wait 3 min'],
    ['too large', async () => json(413, {}), 'Too large'],
    ['refused', async () => json(400, {}), 'Not accepted'],
    ['signed out', async () => json(401, {}), 'Signed out'],
    ['a broken answer', async () => json(200, { ok: true }), 'Not sent'],
    ['a link that is not https', async () => json(200, { mode: 'link', url: 'javascript:alert(1)' }), 'Not sent'],
  ])('DL11 explains %s', async (_name, reply, text) => {
    setup({ replies: [reply] });
    await openForm();
    fill();
    await submit();
    expect(screen.getByRole('alert').textContent).toBe(text);
    expect((screen.getByLabelText('Title') as HTMLInputElement).value).toBe('Broken');
  });

  it('DL12 says when images could not be attached', async () => {
    setup({ replies: [async () => json(200, { mode: 'direct', imagesFailed: 2 })] });
    await openForm();
    fill();
    await submit();
    expect(screen.getByText('2 image(s) lost')).toBeTruthy();
  });

  it('DL13 with links: no screenshot or images, and the answer is a link opened safely', async () => {
    const url = 'https://github.com/acme/feedback/issues/new?title=x';
    const view = setup({ mode: 'link', replies: [async () => json(200, { mode: 'link', url })] });
    await openForm();
    expect(view.capture).not.toHaveBeenCalled();
    expect(screen.getByText('Images cannot travel with a link')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Add images' })).toBeNull();
    expect(await paste([png('a')])).toBe(false);
    fill();
    await submit();
    expect(view.posts[0]?.body['screenshot']).toBeUndefined();
    const link = screen.getByRole('link', { name: 'Open on GitHub' });
    expect([link.getAttribute('href'), link.getAttribute('target'), link.getAttribute('rel')]).toEqual([url, '_blank', 'noopener noreferrer']);
  });

  it.each<[string, () => Promise<string | null>]>([
    ['returns nothing', async () => null],
    ['throws', async () => Promise.reject(new Error('tainted'))],
  ])('DL14 opens without a screenshot when capture %s', async (_name, captureScreenshot) => {
    const view = setup({ config: { captureScreenshot: vi.fn(captureScreenshot) } });
    await openForm();
    expect(screen.getByText('No screenshot')).toBeTruthy();
    fill();
    await submit();
    expect(view.posts[0]?.body['screenshot']).toBeUndefined();
  });

  it('DL15 the capture gets the extra redaction selector, and a second click does not open a second form', async () => {
    const view = setup({ config: { redactSelector: '.private' } });
    const opener = await screen.findByRole('button', { name: 'Open feedback' });
    fireEvent.click(opener);
    fireEvent.click(opener);
    await screen.findByRole('dialog');
    expect(view.capture).toHaveBeenCalledTimes(1);
    expect(view.capture).toHaveBeenCalledWith({ redactSelector: '.private' });
  });
});

describe('name and email', () => {
  const ADA = { name: 'Ada Lovelace', email: 'ada@example.com' };
  const box = () => screen.getByRole('checkbox', { name: 'Include my name and email' }) as HTMLInputElement;
  const noBox = () => screen.queryByRole('checkbox', { name: 'Include my name and email' });

  it('SN1 starts unticked unless the host says otherwise, shows what would be sent, and sends only the choice', async () => {
    const view = setup({ sender: () => ADA });
    const dialog = await openForm();
    expect(box().checked).toBe(false);
    expect(within(dialog).getByText('Ada Lovelace')).toBeTruthy();
    expect(within(dialog).getByText('ada@example.com')).toBeTruthy();
    const described = (box().getAttribute('aria-describedby') ?? '').split(' ').map((id) => document.getElementById(id)?.textContent);
    expect(described).toEqual(['NameAda LovelaceEmailada@example.com', 'Stored privately']);
    fill();
    await submit();
    expect(view.posts[0]?.body['includeSender']).toBe(false);
    expect(JSON.stringify(view.posts[0]?.body)).not.toMatch(/Ada|example\.com/);
  });

  it('SN2 ticking sends yes, still without the values', async () => {
    const view = setup({ sender: () => ADA });
    await openForm();
    fireEvent.click(box());
    fill();
    await submit();
    expect(view.posts[0]?.body['includeSender']).toBe(true);
    expect(JSON.stringify(view.posts[0]?.body)).not.toMatch(/Ada|example\.com/);
  });

  it('SN3 starts ticked when configured so, and can be unticked', async () => {
    const view = setup({ sender: () => ADA, config: { includeSenderByDefault: true } });
    await openForm();
    expect(box().checked).toBe(true);
    fireEvent.click(box());
    fill();
    await submit();
    expect(view.posts[0]?.body['includeSender']).toBe(false);
  });

  it('SN4 keeps the choice through a failure and a closed form, and returns to the default after sending', async () => {
    const view = setup({
      sender: () => ADA,
      config: { includeSenderByDefault: true },
      replies: [async () => json(503, {}), async () => json(200, { mode: 'direct', imagesFailed: 0 })],
    });
    await openForm();
    fireEvent.click(box());
    fill();
    await submit();
    expect(box().checked).toBe(false);
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await openForm();
    expect(box().checked).toBe(false);
    await submit();
    expect(view.posts.map((post) => post.body['includeSender'])).toEqual([false, false]);
    fireEvent.click(screen.getAllByRole('button', { name: 'Close' })[1] as Element);
    await openForm();
    expect(box().checked).toBe(true);
  });

  it('SN5 is not offered for a link, whatever the status says', async () => {
    const view = setup({
      mode: 'link',
      sender: () => ADA,
      config: { includeSenderByDefault: true },
      replies: [async () => json(200, { mode: 'link', url: 'https://github.com/a/b/issues/new' })],
    });
    const dialog = await openForm();
    expect(noBox()).toBeNull();
    expect(dialog.textContent).not.toContain('ada@example.com');
    fill();
    await submit();
    expect(view.posts[0]?.body).not.toHaveProperty('includeSender');
  });

  it('SN6 is not offered without a sender', async () => {
    const view = setup({ config: { includeSenderByDefault: true } });
    await openForm();
    expect(noBox()).toBeNull();
    fill();
    await submit();
    expect(view.posts[0]?.body).not.toHaveProperty('includeSender');
  });

  it('SN7 shows the details as they are when the form opens', async () => {
    let current = ADA;
    const view = setup({ sender: () => current });
    await screen.findByRole('button', { name: 'Open feedback' });
    current = { name: 'Ada King', email: 'countess@example.com' };
    const dialog = await openForm();
    expect(within(dialog).getByText('countess@example.com')).toBeTruthy();
    expect(view.gets).toEqual([ENDPOINT, ENDPOINT]);
  });

  it.each<[string, () => Promise<Response>]>([
    ['fails', async () => Promise.reject(new TypeError('offline'))],
    ['answers a broken sender', async () => json(200, { mode: 'direct', sender: { name: 1 } })],
  ])('SN8 offers nothing when asking again %s', async (_name, again) => {
    let asked = 0;
    const view = setup({
      config: { includeSenderByDefault: true },
      status: async () => ((asked += 1) === 1 ? json(200, { mode: 'direct', sender: ADA }) : again()),
    });
    await openForm();
    expect(noBox()).toBeNull();
    fill();
    await submit();
    expect(view.posts[0]?.body).not.toHaveProperty('includeSender');
  });

  it('SN9 opens anyway, offering nothing, when asking again takes too long', async () => {
    let asked = 0;
    setup({
      status: async () => ((asked += 1) === 1 ? json(200, { mode: 'direct', sender: ADA }) : new Promise<Response>(() => undefined)),
    });
    const opener = await screen.findByRole('button', { name: 'Open feedback' });
    vi.useFakeTimers();
    try {
      fireEvent.click(opener);
      await act(() => vi.advanceTimersByTimeAsync(STATUS_REFRESH_TIMEOUT_MS));
      expect(screen.getByRole('dialog')).toBeTruthy();
      expect(noBox()).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('SN10 masks record ids in the page path unless the sender is included, showing exactly what is sent', async () => {
    const path = '/teams/42/items/0f8fad5b-d9cb-469f-a165-70867728950e/notes';
    history.replaceState(null, '', path);
    try {
      const view = setup({
        sender: () => ADA,
        replies: [async () => json(503, {}), async () => json(200, { mode: 'direct', imagesFailed: 0 })],
      });
      const dialog = await openForm();
      expect(within(dialog).getByText('/teams/:id/items/:id/notes')).toBeTruthy();
      fill();
      await submit();
      expect(view.posts[0]?.body['systemInfo']).toMatchObject({ page: '/teams/:id/items/:id/notes' });
      fireEvent.click(box());
      expect(within(dialog).getByText(path)).toBeTruthy();
      await submit();
      expect(view.posts[1]?.body['systemInfo']).toMatchObject({ page: path });
    } finally {
      history.replaceState(null, '', '/');
    }
  });
});

