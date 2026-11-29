// The example wiring, over a real loopback server.
import type { AddressInfo } from 'node:net';
import express from 'express';
import { describe, expect, it } from 'vitest';
import { feedbackRouter } from '../examples/express-router.ts';
import { FakeFeedbackDelivery } from '../src/server/fakes/feedback/fake-delivery.ts';
import { PNG, image, pngOfSize, requestBody } from './server/fixtures.ts';

const ORIGIN = 'https://app.example.com';
const SENDER = { name: 'Ada Lovelace', email: 'ada@example.com' };

describe('example Express router', () => {
  it('attaches the host\u2019s sender only on request, and refuses one sent by the browser', async () => {
    const delivery = new FakeFeedbackDelivery();
    const app = express();
    app.use(
      '/api/feedback',
      feedbackRouter({ productKey: 'demo-app', publicOrigin: ORIGIN, delivery, userIdOf: () => 'u1', senderOf: () => SENDER }),
    );
    const server = app.listen(0, '127.0.0.1');
    await new Promise((resolve) => server.once('listening', resolve));
    const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/feedback`;
    const post = (body: unknown) =>
      fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', Origin: ORIGIN }, body: JSON.stringify(body) });
    try {
      expect((await post(requestBody({ includeSender: true, email: 'someone@else.example.com' }))).status).toBe(400);
      expect((await post(requestBody({ includeSender: true }))).status).toBe(200);
      expect(delivery.reports.map((report) => report.sender)).toEqual([SENDER]);
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });

  it('guards, limits and files reports', async () => {
    const delivery = new FakeFeedbackDelivery();
    const app = express();
    app.use(
      '/api/feedback',
      feedbackRouter({
        productKey: 'demo-app',
        publicOrigin: ORIGIN,
        delivery,
        userIdOf: (req) => req.get('X-Test-User') ?? null, // a stand-in for a real session
        senderOf: () => SENDER,
      }),
    );
    app.use(express.json());
    const server = app.listen(0, '127.0.0.1');
    await new Promise((resolve) => server.once('listening', resolve));
    const url = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/feedback`;
    const post = (body: unknown, headers: Record<string, string> = { 'X-Test-User': 'u1', Origin: ORIGIN }) =>
      fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', ...headers }, body: JSON.stringify(body) });
    try {
      expect((await fetch(url)).status).toBe(401);
      const status = await fetch(url, { headers: { 'X-Test-User': 'u1' } });
      expect(await status.json()).toEqual({ mode: 'direct', sender: SENDER });
      expect(status.headers.get('Cache-Control')).toBe('no-store');
      expect((await post(requestBody(), { 'X-Test-User': 'u1' })).status).toBe(403);
      const large = image(pngOfSize(1_048_576));
      expect((await post(requestBody({ screenshot: image(PNG), images: [large, large] }))).status).toBe(200);
      expect((await post({})).status).toBe(400);
      for (let i = 0; i < 8; i += 1) await post({});
      const limited = await post(requestBody());
      expect(limited.status).toBe(429);
      expect(Number(limited.headers.get('Retry-After'))).toBeGreaterThan(0);
      expect(delivery.reports).toHaveLength(1);
      expect(delivery.reports[0]?.sender).toBeNull(); // not asked for
    } finally {
      server.closeAllConnections();
      server.close();
    }
  });
});
