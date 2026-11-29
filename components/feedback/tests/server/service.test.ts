import { describe, expect, it } from 'vitest';
import { FakeFeedbackDelivery } from '../../src/server/fakes/feedback/fake-delivery.ts';
import { FeedbackError, createFeedbackService } from '../../src/server/services/feedback/index.ts';
import type { FeedbackServiceOptions } from '../../src/server/services/feedback/index.ts';
import { GIF, JPEG, OTHER_ID, PNG, SUBMISSION_ID, SVG, WEBP, image, pngOfSize, requestBody, sequence } from './fixtures.ts';

const MiB = 1_048_576;

function setup(extra: Partial<FeedbackServiceOptions> = {}) {
  const delivery = new FakeFeedbackDelivery();
  const clock = { ms: 1_000_000 };
  const service = createFeedbackService({
    delivery,
    productKey: 'demo-app',
    now: () => clock.ms,
    newId: sequence(),
    ...extra,
  });
  return { service, delivery, clock };
}

async function refusal(work: () => unknown): Promise<FeedbackError> {
  try {
    await work();
  } catch (err) {
    expect(err).toBeInstanceOf(FeedbackError);
    return err as FeedbackError;
  }
  throw new Error('expected a FeedbackError');
}
const paths = (error: FeedbackError): string[] => error.issues.map((issue) => issue.path);

describe('feedback service', () => {
  it('FS1 without a delivery the feature is off and refuses to take anything', async () => {
    const { service } = setup({ delivery: null });
    expect(service.status()).toEqual({ mode: 'off' });
    expect((await refusal(() => service.admit('u1'))).code).toBe('disabled');
    expect((await refusal(() => service.submit('u1', requestBody()))).code).toBe('disabled');
  });

  it('FS1b the status names the delivery mode', () => {
    expect(setup().service.status()).toEqual({ mode: 'direct' });
    expect(setup({ delivery: new FakeFeedbackDelivery('link') }).service.status()).toEqual({ mode: 'link' });
  });

  it('FS2 a valid report reaches the delivery, cleaned up and labelled with the configured product', async () => {
    const { service, delivery } = setup();
    const result = await service.submit(
      'u1',
      requestBody({
        id: SUBMISSION_ID.toUpperCase(),
        title: '  Save \n button  ',
        description: '  steps  ',
        systemInfo: { page: '/x', userAgent: 'y'.repeat(400) },
      }),
    );
    expect(result).toEqual({ mode: 'direct', imagesFailed: 0 });
    expect(delivery.reports).toEqual([
      {
        submissionId: SUBMISSION_ID,
        productKey: 'demo-app',
        type: 'bug',
        severity: 'warning',
        title: 'Save button',
        description: 'steps',
        images: [],
        systemInfo: [['page', '/x'], ['userAgent', 'y'.repeat(300)]],
        sender: null,
      },
    ]);
  });

  it('FS3 only a bug has a severity; a bug without one is an error', async () => {
    const { service, delivery } = setup();
    await service.submit('u1', requestBody({ severity: undefined }));
    await service.submit('u1', requestBody({ id: OTHER_ID, type: 'requirement', severity: 'critical' }));
    expect(delivery.reports.map((r) => [r.type, r.severity])).toEqual([['bug', 'error'], ['requirement', null]]);
  });

  it.each<[string, unknown, string]>([
    ['no object', 'text', ''],
    ['a list', [], ''],
    ['no id', requestBody({ id: undefined }), 'id'],
    ['an id that is a path', requestBody({ id: '../../etc' }), 'id'],
    ['an unknown type', requestBody({ type: 'feature' }), 'type'],
    ['an unknown severity', requestBody({ severity: 'huge' }), 'severity'],
    ['a blank title', requestBody({ title: '   ' }), 'title'],
    ['a long title', requestBody({ title: 'x'.repeat(121) }), 'title'],
    ['a blank description', requestBody({ description: '' }), 'description'],
    ['a long description', requestBody({ description: 'x'.repeat(5001) }), 'description'],
    ['an unknown field', requestBody({ recipient: 'someone' }), 'recipient'],
    ['system info that is a list', requestBody({ systemInfo: [] }), 'systemInfo'],
    ['a bad system info name', requestBody({ systemInfo: { 'a b': 'x' } }), 'systemInfo'],
    ['a system info number', requestBody({ systemInfo: { a: 1 } }), 'systemInfo'],
    ['too much system info', requestBody({ systemInfo: Object.fromEntries(Array.from({ length: 21 }, (_, i) => [`k${i}`, 'v'])) }), 'systemInfo'],
  ])('FS4 refuses %s', async (_name, body, path) => {
    const { service, delivery } = setup();
    const error = await refusal(() => service.submit('u1', body));
    expect(error.code).toBe('invalid');
    expect(paths(error)).toContain(path);
    expect(delivery.reports).toEqual([]);
  });

  it('FS4b accepts the longest title and description', async () => {
    const { service } = setup();
    await expect(service.submit('u1', requestBody({ title: 'x'.repeat(120), description: 'y'.repeat(5000) }))).resolves.toBeDefined();
  });

  it('FS5 the format comes from the bytes, and the server names every file', async () => {
    const { service, delivery } = setup();
    await service.submit('u1', requestBody({ screenshot: image(JPEG), images: [image(PNG), image(WEBP)] }));
    expect(delivery.reports[0]?.images.map(({ kind, format, fileName }) => [kind, format, fileName])).toEqual([
      ['screenshot', 'jpeg', 'file-1.jpg'],
      ['attachment', 'png', 'file-2.png'],
      ['attachment', 'webp', 'file-3.webp'],
    ]);
    expect(Buffer.from(delivery.reports[0]?.images[0]?.bytes ?? [])).toEqual(JPEG);
  });

  it.each<[string, unknown, string]>([
    ['a GIF', { screenshot: image(GIF) }, 'screenshot'],
    ['an SVG', { images: [image(SVG)] }, 'images.0'],
    ['text', { images: [image(Buffer.from('hello world, not an image'))] }, 'images.0'],
    ['a RIFF that is not WebP', { images: [image(Buffer.from('RIFF\0\0\0\0WAVEfmt '))] }, 'images.0'],
    ['a data URL', { screenshot: { data: `data:image/png;base64,${PNG.toString('base64')}` } }, 'screenshot'],
    ['broken base64', { screenshot: { data: 'abc' } }, 'screenshot'],
    ['an empty image', { screenshot: { data: '' } }, 'screenshot'],
    ['a name chosen by the sender', { screenshot: { ...image(PNG), name: '../x.png' } }, 'screenshot'],
    ['a screenshot that is a string', { screenshot: PNG.toString('base64') }, 'screenshot'],
    ['images that are not a list', { images: image(PNG) }, 'images'],
    ['five images', { images: Array.from({ length: 5 }, () => image(PNG)) }, 'images'],
    ['an image one byte too large', { screenshot: image(pngOfSize(MiB + 1)) }, 'screenshot'],
    ['a far too large image', { images: [image(pngOfSize(2 * MiB))] }, 'images.0'],
  ])('FS6 refuses %s', async (_name, extra, path) => {
    const { service, delivery } = setup();
    const error = await refusal(() => service.submit('u1', requestBody(extra as Record<string, unknown>)));
    expect(paths(error)).toContain(path);
    expect(delivery.reports).toEqual([]);
  });

  it('FS6b accepts a screenshot and four images of the largest size', async () => {
    const { service, delivery } = setup();
    const largest = image(pngOfSize(MiB));
    await service.submit('u1', requestBody({ screenshot: largest, images: [largest, largest, largest, largest] }));
    expect(delivery.reports[0]?.images).toHaveLength(5);
  });

  it('FS7 one submission id files one report per user, even when sent twice at once', async () => {
    const { service, delivery } = setup();
    const [first, second] = await Promise.all([service.submit('u1', requestBody()), service.submit('u1', requestBody())]);
    const third = await service.submit('u1', requestBody({ title: 'Changed' }));
    expect(second).toEqual(first);
    expect(third).toEqual(first);
    expect(delivery.reports).toHaveLength(1);
  });

  it('FS7b the same id from another user is another report', async () => {
    const { service, delivery } = setup();
    await service.submit('u1', requestBody());
    await service.submit('u2', requestBody());
    expect(delivery.reports).toHaveLength(2);
  });

  it('FS8 a failed delivery hides the reason and the same id can be tried again', async () => {
    const { service, delivery } = setup();
    delivery.failing = true;
    const error = await refusal(() => service.submit('u1', requestBody()));
    expect(error.code).toBe('delivery_failed');
    expect(error.message).toBe('feedback_delivery_failed');
    expect(error.cause).toBeUndefined();
    delivery.failing = false;
    await expect(service.submit('u1', requestBody())).resolves.toEqual({ mode: 'direct', imagesFailed: 0 });
    expect(delivery.reports).toHaveLength(1);
  });

  it('FS9 each user has their own limit, which frees up as time passes', async () => {
    const { service, clock } = setup({ rateLimit: { max: 2, windowMs: 60_000 } });
    service.admit('u1');
    clock.ms += 10_000;
    service.admit('u1');
    const error = await refusal(() => service.admit('u1'));
    expect(error.code).toBe('rate_limited');
    expect(error.retryAfterSeconds).toBe(50);
    expect(() => service.admit('u2')).not.toThrow();
    clock.ms += 50_000;
    expect(() => service.admit('u1')).not.toThrow();
    expect((await refusal(() => service.admit('u1'))).code).toBe('rate_limited');
  });

  it('FS9b the default limit is ten attempts an hour', async () => {
    const { service } = setup();
    for (let i = 0; i < 10; i += 1) service.admit('u1');
    expect((await refusal(() => service.admit('u1'))).retryAfterSeconds).toBe(3600);
  });

  const ADA = { name: 'Ada Lovelace', email: 'ada@example.com' };

  it('FS11 offers the sender only when it files the report itself', () => {
    expect(setup().service.status(ADA)).toEqual({ mode: 'direct', sender: ADA });
    expect(setup({ delivery: new FakeFeedbackDelivery('link') }).service.status(ADA)).toEqual({ mode: 'link' });
    expect(setup({ delivery: null }).service.status(ADA)).toEqual({ mode: 'off' });
    for (const none of [undefined, null, { name: ' ', email: '' }]) {
      expect(setup().service.status(none)).toEqual({ mode: 'direct' });
    }
  });

  it('FS12 attaches the host\u2019s sender only when the user asked, exactly as the status showed it', async () => {
    const { service, delivery } = setup();
    const untidy = { name: '  Ada \n\t Love\u202Elace\u0007\u200B ', email: ' ada@example.com ' };
    const shown = service.status(untidy).sender;
    expect(shown).toEqual({ name: 'Ada Lovelace', email: 'ada@example.com' });
    await service.submit('u1', requestBody({ includeSender: true }), untidy);
    await service.submit('u1', requestBody({ id: OTHER_ID, includeSender: false }), untidy);
    await service.submit('u2', requestBody(), untidy);
    await service.submit('u3', requestBody({ includeSender: true }));
    expect(delivery.reports.map((r) => r.sender)).toEqual([shown, null, null, null]);
    expect(JSON.stringify(delivery.reports.slice(1))).not.toMatch(/Ada|example\.com/);
  });

  it('FS12b limits the length of a name and an address', () => {
    const sender = setup().service.status({ name: 'n'.repeat(500), email: 'e'.repeat(500) }).sender;
    expect([sender?.name.length, sender?.email.length]).toEqual([200, 320]);
  });

  it('FS13 never attaches a sender to a report filed through a link', async () => {
    const delivery = new FakeFeedbackDelivery('link');
    const { service } = setup({ delivery });
    await service.submit('u1', requestBody({ includeSender: true }), ADA);
    expect(delivery.reports[0]?.sender).toBeNull();
  });

  it.each<[string, Record<string, unknown>, string]>([
    ['a sender', { sender: ADA }, 'sender'],
    ['a name', { name: 'Mallory' }, 'name'],
    ['an email', { email: 'mallory@example.com' }, 'email'],
    ['a sender name', { senderName: 'Mallory' }, 'senderName'],
    ['a sender in place of the choice', { includeSender: ADA }, 'includeSender'],
    ['a text for the choice', { includeSender: 'true' }, 'includeSender'],
    ['a name in the system info', { systemInfo: { Name: 'Mallory' } }, 'systemInfo.Name'],
    ['an email in the system info', { systemInfo: { email: 'mallory@example.com' } }, 'systemInfo.email'],
    ['a sender email in the system info', { systemInfo: { senderEmail: 'm@example.com' } }, 'systemInfo.senderEmail'],
  ])('FS14 refuses a request that supplies %s', async (_name, extra, path) => {
    const { service, delivery } = setup();
    const error = await refusal(() => service.submit('u1', requestBody({ includeSender: true, ...extra }), ADA));
    expect(error.code).toBe('invalid');
    expect(paths(error)).toContain(path);
    expect(JSON.stringify(error.issues)).not.toMatch(/Mallory|Ada|@/);
    expect(delivery.reports).toEqual([]);
  });

  it.each(['', 'Demo', '-x', 'a/b', '..', 'a'.repeat(41)])('FS10 the product key %j is refused at start-up', (productKey) => {
    expect(() => setup({ productKey })).toThrow('invalid feedback product key');
  });
});
