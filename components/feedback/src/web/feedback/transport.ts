// How the form talks to the server: `GET <endpoint>` for the status, `POST <endpoint>` to send.
import { FEEDBACK_MODES } from './contract.ts';
import type { FeedbackRequest, FeedbackResult, FeedbackStatus } from './contract.ts';

export type FeedbackFailure = 'invalid' | 'rate_limited' | 'too_large' | 'signed_out' | 'unavailable' | 'network';

export class FeedbackSendError extends Error {
  override readonly name = 'FeedbackSendError';
  readonly reason: FeedbackFailure;
  readonly retryAfterSeconds: number | null;

  constructor(reason: FeedbackFailure, retryAfterSeconds: number | null = null) {
    super(`feedback_${reason}`);
    this.reason = reason;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export interface FeedbackTransport {
  status(): Promise<FeedbackStatus>;
  send(request: FeedbackRequest): Promise<FeedbackResult>;
}

export const FEEDBACK_SEND_TIMEOUT_MS = 120_000;

const REASONS: Readonly<Record<number, FeedbackFailure>> = {
  400: 'invalid',
  401: 'signed_out',
  413: 'too_large',
  429: 'rate_limited',
};

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null;

function isResult(value: unknown): value is FeedbackResult {
  if (!isRecord(value)) return false;
  if (value['mode'] === 'direct') return typeof value['imagesFailed'] === 'number';
  // Only an https address is ever turned into a link.
  return value['mode'] === 'link' && typeof value['url'] === 'string' && value['url'].startsWith('https://');
}

const isSender = (value: unknown): boolean =>
  isRecord(value) && typeof value['name'] === 'string' && typeof value['email'] === 'string';

const isStatus = (value: unknown): value is FeedbackStatus =>
  isRecord(value) &&
  FEEDBACK_MODES.some((mode) => mode === value['mode']) &&
  (value['sender'] === undefined || isSender(value['sender']));

export function createFeedbackTransport(endpoint: string, fetchImpl?: typeof fetch): FeedbackTransport {
  async function call<T>(init: RequestInit, accepts: (value: unknown) => value is T): Promise<T> {
    let response: Response;
    try {
      response = await (fetchImpl ?? globalThis.fetch)(endpoint, { ...init, credentials: 'same-origin' });
    } catch {
      throw new FeedbackSendError('network');
    }
    if (!response.ok) {
      const after = Number(response.headers.get('Retry-After'));
      throw new FeedbackSendError(REASONS[response.status] ?? 'unavailable', after > 0 ? after : null);
    }
    const body: unknown = await response.json().catch(() => undefined);
    if (!accepts(body)) throw new FeedbackSendError('unavailable');
    return body;
  }

  return {
    status: () => call({ headers: { Accept: 'application/json' } }, isStatus),
    send: (request) =>
      call(
        {
          method: 'POST',
          headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
          body: JSON.stringify(request),
          ...(typeof AbortSignal.timeout === 'function' ? { signal: AbortSignal.timeout(FEEDBACK_SEND_TIMEOUT_MS) } : {}),
        },
        isResult,
      ),
  };
}
