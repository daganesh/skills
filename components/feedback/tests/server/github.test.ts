import { createServer } from 'node:http';
import type { IncomingMessage, Server, ServerResponse } from 'node:http';
import type { AddressInfo } from 'node:net';
import { afterEach, describe, expect, it } from 'vitest';
import { createGitHubFeedbackDelivery } from '../../src/server/infra/feedback/index.ts';
import type { GitHubFeedbackOptions } from '../../src/server/infra/feedback/index.ts';
import { JPEG, PNG, SUBMISSION_ID, report, stored } from './fixtures.ts';

const TOKEN = 'not-a-real-token-0123456789';
const REPO = 'acme/feedback';
const API = 'https://api.github.com/repos/acme/feedback';
const UPSTREAM_SECRET = 'UPSTREAM-ERROR-DETAIL';

interface Call {
  readonly method: string;
  readonly url: string;
  readonly path: string; // after /repos/<repo>
  readonly headers: Record<string, string>;
  readonly redirect: string | undefined;
  readonly body: Record<string, unknown> | undefined;
}
type Reply = [number, unknown];
type Route = (call: Call) => Reply | undefined;

/** A GitHub stand-in: `override` answers first; otherwise everything succeeds and the asset branch exists. */
function fakeGitHub(override: Route = () => undefined) {
  const calls: Call[] = [];
  const logs: { message: string; fields: unknown }[] = [];
  const usual: Route = ({ method, path, body }) => {
    if (method === 'GET' && path === '/git/ref/heads/feedback-assets') return [200, { object: { sha: 'abc' } }];
    if (method === 'PUT') return [201, {}];
    if (path === '/labels') return [201, {}];
    if (path === '/issues') return [201, { number: 7, labels: (body?.['labels'] as string[]).map((name) => ({ name })) }];
    return [404, { message: UPSTREAM_SECRET }];
  };
  const fetchImpl = (async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input);
    const call: Call = {
      method: init?.method ?? 'GET',
      url,
      path: url.slice(API.length),
      headers: init?.headers as Record<string, string>,
      redirect: init?.redirect,
      body: typeof init?.body === 'string' ? (JSON.parse(init.body) as Record<string, unknown>) : undefined,
    };
    calls.push(call);
    const [status, json] = override(call) ?? usual(call) ?? [500, {}];
    return new Response(JSON.stringify(json), { status });
  }) as typeof fetch;
  const options: GitHubFeedbackOptions = {
    repo: REPO,
    token: TOKEN,
    fetch: fetchImpl,
    logger: { warn: (message, fields) => void logs.push({ message, fields }) },
  };
  const of = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path);
  return { calls, logs, options, of, delivery: createGitHubFeedbackDelivery(options) };
}

const issueOf = (calls: Call[]) => calls.find((c) => c.method === 'POST' && c.path === '/issues')?.body as
  | { title: string; body: string; labels: string[] }
  | undefined;

const SHOT = stored('screenshot', 'aaaa.png', PNG);
const PHOTO = stored('attachment', 'bbbb.jpg', JPEG);

describe('GitHub delivery with a token', () => {
  it('FG1 files one issue labelled for the product, with the images committed under the product folder', async () => {
    const hub = fakeGitHub();
    expect(hub.delivery.mode).toBe('direct');
    await expect(hub.delivery.deliver(report({ images: [SHOT, PHOTO] }))).resolves.toEqual({ mode: 'direct', imagesFailed: 0 });
    const puts = hub.calls.filter((c) => c.method === 'PUT');
    expect(puts.map((c) => c.path)).toEqual(['/contents/demo-app/aaaa.png', '/contents/demo-app/bbbb.jpg']);
    expect(puts[0]?.body).toEqual({
      message: `Image for feedback ${SUBMISSION_ID}`,
      content: PNG.toString('base64'),
      branch: 'feedback-assets',
    });
    const issue = issueOf(hub.calls);
    expect(issue?.title).toBe('[error] Save button does nothing');
    expect(issue?.labels).toEqual(['product:demo-app', 'feedback', 'bug', 'severity: error']);
    expect(issue?.body).toContain('![Screenshot](https://github.com/acme/feedback/raw/feedback-assets/demo-app/aaaa.png)');
    expect(issue?.body).toContain('![Attached image 1](https://github.com/acme/feedback/raw/feedback-assets/demo-app/bbbb.jpg)');
    expect(issue?.body).toContain('page: /settings');
    expect(issue?.body).not.toContain(PNG.toString('base64'));
  });

  const SENDER = { name: 'SENDER-NAME', email: 'sender-address@example.com' };

  it('FG1c puts the sender in the issue body and nowhere else: not the title, labels, file names or commits', async () => {
    const hub = fakeGitHub();
    await hub.delivery.deliver(report({ sender: SENDER, images: [SHOT] }));
    const carrying = hub.calls.filter((c) => /SENDER-NAME|sender-address/.test(c.url + JSON.stringify(c.body ?? {})));
    expect(carrying.map((c) => `${c.method} ${c.path}`)).toEqual(['POST /issues']);
    const issue = issueOf(hub.calls);
    expect(issue?.title + JSON.stringify(issue?.labels)).not.toMatch(/SENDER-NAME|sender-address/);
    expect(issue?.body).toContain('Name: SENDER-NAME\nEmail: sender-address@example.com');
  });

  it('FG1d logs nothing about the sender when GitHub refuses', async () => {
    const hub = fakeGitHub(({ method }) => (method === 'GET' ? undefined : [500, { message: SENDER.email }]));
    await expect(hub.delivery.deliver(report({ sender: SENDER, images: [SHOT] }))).rejects.toThrow();
    expect(hub.logs.length).toBeGreaterThan(0);
    expect(JSON.stringify(hub.logs)).not.toMatch(/SENDER-NAME|sender-address/);
  });

  it.each([
    ['requirement', 'enhancement'],
    ['other', 'question'],
  ] as const)('FG1b a %s is labelled %s, without a severity', async (type, label) => {
    const hub = fakeGitHub();
    await hub.delivery.deliver(report({ type, severity: null }));
    expect(issueOf(hub.calls)?.labels).toEqual(['product:demo-app', 'feedback', label]);
    expect(issueOf(hub.calls)?.title).toBe(`[${type}] Save button does nothing`);
    expect(hub.calls.some((c) => c.path.startsWith('/git/') || c.method === 'PUT')).toBe(false); // no images
  });

  it('FG2 the token goes only in the Authorization header, to the API, without following redirects', async () => {
    const hub = fakeGitHub();
    await hub.delivery.deliver(report({ images: [SHOT] }));
    expect(hub.calls.length).toBeGreaterThan(3);
    for (const call of hub.calls) {
      expect(call.url.startsWith(`${API}/`) || call.url === API).toBe(true);
      expect(call.headers['Authorization']).toBe(`Bearer ${TOKEN}`);
      expect(call.headers['X-GitHub-Api-Version']).toBe('2026-03-10');
      expect(call.redirect).toBe('manual');
      expect(call.url + JSON.stringify(call.body ?? {})).not.toContain(TOKEN);
    }
  });

  it('FG3 creates missing labels first, treats an existing one as fine, and remembers them', async () => {
    const hub = fakeGitHub(({ path, body }) => (path === '/labels' && body?.['name'] === 'feedback' ? [422, {}] : undefined));
    await hub.delivery.deliver(report());
    await hub.delivery.deliver(report());
    expect(hub.of('POST', '/labels').map((c) => c.body?.['name'])).toEqual(['product:demo-app', 'feedback', 'bug', 'severity: error']);
    const order = hub.calls.map((c) => c.path);
    expect(order.indexOf('/labels')).toBeLessThan(order.indexOf('/issues'));
    expect(hub.logs).toEqual([]);
  });

  it('FG3b adds labels GitHub dropped from the new issue', async () => {
    const hub = fakeGitHub(({ path, body }) => {
      if (path === '/issues') return [201, { number: 7, labels: [{ name: 'Feedback' }] }];
      if (path === '/issues/7/labels') return [200, (body?.['labels'] as string[]).map((name) => ({ name }))];
      return undefined;
    });
    await hub.delivery.deliver(report());
    expect(hub.of('POST', '/issues/7/labels').map((c) => c.body)).toEqual([
      { labels: ['product:demo-app', 'bug', 'severity: error'] },
    ]);
    expect(hub.logs).toEqual([]);
  });

  it('FG3c a product label that cannot be set is logged, and the report still counts as filed', async () => {
    const hub = fakeGitHub(({ path }) => {
      if (path === '/issues') return [201, { number: 7, labels: [] }];
      return path === '/issues/7/labels' ? [403, { message: UPSTREAM_SECRET }] : undefined;
    });
    await expect(hub.delivery.deliver(report())).resolves.toMatchObject({ mode: 'direct' });
    expect(hub.logs.map((l) => (l.fields as { step: string }).step)).toEqual(['add labels', 'product label missing']);
  });

  it('FG4 creates the side branch from the default branch when it is missing', async () => {
    const hub = fakeGitHub(({ method, path }) => {
      if (path === '/git/ref/heads/feedback-assets') return [404, {}];
      if (method === 'GET' && path === '') return [200, { default_branch: 'main' }];
      if (path === '/git/ref/heads/main') return [200, { object: { sha: 'f00d' } }];
      return path === '/git/refs' ? [201, {}] : undefined;
    });
    await expect(hub.delivery.deliver(report({ images: [SHOT] }))).resolves.toMatchObject({ imagesFailed: 0 });
    expect(hub.of('POST', '/git/refs').map((c) => c.body)).toEqual([{ ref: 'refs/heads/feedback-assets', sha: 'f00d' }]);
  });

  it('FG5 images that cannot be stored never stop the report, which says so', async () => {
    const hub = fakeGitHub(({ method }) => (method === 'PUT' ? [403, { message: UPSTREAM_SECRET }] : undefined));
    await expect(hub.delivery.deliver(report({ images: [SHOT, PHOTO] }))).resolves.toEqual({ mode: 'direct', imagesFailed: 2 });
    expect(issueOf(hub.calls)?.body).toContain('_2 image(s) could not be stored with this report._');
    expect(issueOf(hub.calls)?.body).not.toContain('![');
  });

  it('FG5b an empty repository (no branch to start from) still takes the report', async () => {
    const hub = fakeGitHub(({ method, path }) => {
      if (path.startsWith('/git/ref/heads/feedback-assets')) return [404, {}];
      if (method === 'GET' && path === '') return [200, { default_branch: 'main' }];
      return path === '/git/ref/heads/main' ? [409, {}] : undefined;
    });
    await expect(hub.delivery.deliver(report({ images: [SHOT] }))).resolves.toEqual({ mode: 'direct', imagesFailed: 1 });
    expect(hub.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it('FG6 retries a commit that lost a race, a limited number of times', async () => {
    let conflicts = 1;
    const once = fakeGitHub(({ method }) => (method === 'PUT' && conflicts-- > 0 ? [409, {}] : undefined));
    await expect(once.delivery.deliver(report({ images: [SHOT] }))).resolves.toMatchObject({ imagesFailed: 0 });
    expect(once.calls.filter((c) => c.method === 'PUT')).toHaveLength(2);
    const always = fakeGitHub(({ method }) => (method === 'PUT' ? [409, {}] : undefined));
    await expect(always.delivery.deliver(report({ images: [SHOT] }))).resolves.toMatchObject({ imagesFailed: 1 });
    expect(always.calls.filter((c) => c.method === 'PUT')).toHaveLength(3);
  });

  it('FG7 commits run one at a time, also across reports', async () => {
    let running = 0;
    let most = 0;
    const hub = fakeGitHub();
    const base = hub.options.fetch as typeof fetch;
    const delivery = createGitHubFeedbackDelivery({
      ...hub.options,
      fetch: (async (input: string, init?: RequestInit) => {
        if (init?.method !== 'PUT') return base(input, init);
        most = Math.max(most, (running += 1));
        await new Promise((resolve) => setImmediate(resolve));
        running -= 1;
        return base(input, init);
      }) as typeof fetch,
    });
    await Promise.all([delivery.deliver(report({ images: [SHOT, PHOTO] })), delivery.deliver(report({ images: [SHOT] }))]);
    expect(most).toBe(1);
  });

  it('FG8 a file name that is not a plain server name is never put in a path', async () => {
    const hub = fakeGitHub();
    const odd = stored('attachment', '../../.github/workflows/x.png');
    await expect(hub.delivery.deliver(report({ images: [odd] }))).resolves.toMatchObject({ imagesFailed: 1 });
    expect(hub.calls.some((c) => c.method === 'PUT')).toBe(false);
  });

  it.each([301, 302, 307, 401, 403, 404, 410, 422, 500])(
    'FG9 GitHub answering %i fails the delivery without repeating anything it said or the token',
    async (status) => {
      const hub = fakeGitHub(({ path }) => (path === '/issues' ? [status, { message: `${UPSTREAM_SECRET} ${TOKEN}` }] : undefined));
      const error = await hub.delivery.deliver(report()).then(() => null, (err: unknown) => err as Error);
      expect(error?.message).toBe('the issue was not created');
      expect(error?.cause).toBeUndefined();
      expect(hub.of('POST', '/issues')).toHaveLength(1);
      expect(hub.logs).toEqual([{ message: 'feedback_github', fields: { step: 'create issue', status } }]);
    },
  );

  it('FG10 a network error is logged by step only: its message could quote the request', async () => {
    const logs: unknown[] = [];
    const delivery = createGitHubFeedbackDelivery({
      repo: REPO,
      token: TOKEN,
      fetch: (async () => {
        throw new TypeError(`invalid header value Bearer ${TOKEN}`);
      }) as typeof fetch,
      logger: { warn: (message, fields) => void logs.push({ message, fields }) },
    });
    const error = await delivery.deliver(report({ images: [SHOT] })).then(() => null, (err: unknown) => err as Error);
    expect(error?.message).toBe('the issue was not created');
    expect(JSON.stringify(logs) + String(error?.stack)).not.toContain(TOKEN);
    expect(logs).toContainEqual({ message: 'feedback_github', fields: { step: 'create issue', status: null } });
  });

  it.each(['acme', 'acme/x/../../other', 'acme/x?y', '../x'])('FG11b refuses the repository %j', (repo) => {
    expect(() => createGitHubFeedbackDelivery({ repo, token: TOKEN })).toThrow('owner/name');
  });

  it('FG11 refuses an API address that would send the token over plain http elsewhere', () => {
    const make = (apiUrl: string) => () => createGitHubFeedbackDelivery({ repo: REPO, token: TOKEN, apiUrl });
    expect(make('http://github.example.com')).toThrow('must use https');
    expect(make('ftp://127.0.0.1')).toThrow('must use https');
    expect(make('http://127.0.0.1:9')).not.toThrow();
  });
});

describe('GitHub delivery against a local server', () => {
  const servers: Server[] = [];
  afterEach(async () => {
    for (const server of servers.splice(0)) {
      server.closeAllConnections();
      await new Promise((resolve) => server.close(resolve));
    }
  });
  async function listen(handler: (req: IncomingMessage, res: ServerResponse) => void): Promise<string> {
    const server = createServer(handler);
    servers.push(server);
    await new Promise<void>((resolve) => server.listen(0, '127.0.0.1', () => resolve()));
    return `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
  }

  it('FG12 does not follow a redirect with the real fetch', async () => {
    const elsewhere: string[] = [];
    const target = await listen((req, res) => {
      elsewhere.push(req.url ?? '');
      res.end('{}');
    });
    const asked: string[] = [];
    const apiUrl = await listen((req, res) => {
      asked.push(`${req.method} ${req.url}`);
      res.writeHead(307, { Location: `${target}/stolen` }).end();
    });
    const delivery = createGitHubFeedbackDelivery({ repo: REPO, token: TOKEN, apiUrl });
    await expect(delivery.deliver(report({ images: [SHOT] }))).rejects.toThrow('the issue was not created');
    expect(asked).toContain('POST /repos/acme/feedback/issues');
    expect(elsewhere).toEqual([]);
  });

  it('FG13 gives up on a server that never answers', async () => {
    const apiUrl = await listen(() => undefined);
    const delivery = createGitHubFeedbackDelivery({ repo: REPO, token: TOKEN, apiUrl, timeoutMs: 50 });
    await expect(delivery.deliver(report())).rejects.toThrow('the issue was not created');
  });
});

describe('GitHub delivery without a token', () => {
  const noNetwork = (async () => {
    throw new Error('no call expected');
  }) as typeof fetch;
  const delivery = createGitHubFeedbackDelivery({ repo: REPO, token: null, fetch: noNetwork });

  it('FG14 answers a prefilled new-issue link and calls nothing', async () => {
    expect(delivery.mode).toBe('link');
    const result = await delivery.deliver(report({ images: [SHOT] }));
    if (result.mode !== 'link') throw new Error('expected a link');
    const url = new URL(result.url);
    expect(url.origin + url.pathname).toBe('https://github.com/acme/feedback/issues/new');
    expect(url.searchParams.get('title')).toBe('[error] Save button does nothing');
    expect(url.searchParams.get('labels')).toBe('product:demo-app,feedback,bug,severity: error');
    expect(url.searchParams.get('body')).toContain('Press save. Nothing happens.');
    expect(url.searchParams.get('body')).toContain('A link cannot carry images');
    expect(url.searchParams.get('body')).not.toContain('![');
  });

  it('FG14b never puts the sender in the link, long or short', async () => {
    for (const description of ['short', 'x'.repeat(5000)]) {
      const sender = { name: 'SENDER-NAME', email: 'sender-address@example.com' };
      const result = await delivery.deliver(report({ sender, description }));
      if (result.mode !== 'link') throw new Error('expected a link');
      expect(decodeURIComponent(result.url.replace(/\+/g, ' '))).not.toMatch(/SENDER-NAME|sender-address|### Sender/);
    }
  });

  it.each([
    ['long ascii', 'x'.repeat(5000)],
    ['long non-Latin text', '漢'.repeat(5000)],
    ['emoji', '\u{1F600}'.repeat(2500)],
  ])('FG15 keeps the link short enough with %s, with the text still closed in its block', async (_name, description) => {
    const result = await delivery.deliver(report({ description, systemInfo: [['userAgent', 'u'.repeat(300)]] }));
    if (result.mode !== 'link') throw new Error('expected a link');
    expect(result.url.length).toBeLessThanOrEqual(8000);
    const body = new URL(result.url).searchParams.get('body') ?? '';
    const fences = body.match(/^```(text)?$/gm) ?? [];
    expect(fences.length).toBeGreaterThanOrEqual(2);
    expect(fences.filter((fence) => fence === '```text')).toHaveLength(fences.length / 2); // every block is closed
    expect(body).toContain(`submission ${SUBMISSION_ID}</sub>`);
  });
});
