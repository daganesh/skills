// The server side of the feedback component: who may send how often, one report per submission id, and delivery.
// State is in memory, so it assumes one server process and is empty again after a restart.
import type {
  FeedbackDelivery,
  FeedbackResult,
  FeedbackSender,
  FeedbackStatus,
} from '../../ports/feedback/index.ts';
import { FeedbackError } from './errors.ts';
import { parseFeedbackRequest } from './parse.ts';
import { cleanSender } from './sender.ts';

export interface FeedbackRateLimit {
  readonly max: number; // attempts allowed per user in the window
  readonly windowMs: number;
}

export const DEFAULT_FEEDBACK_RATE_LIMIT: FeedbackRateLimit = { max: 10, windowMs: 3_600_000 };
/** The product key becomes a label (`product:<key>`, at most 50 characters) and a folder name. */
export const FEEDBACK_PRODUCT_KEY_PATTERN = /^[a-z0-9][a-z0-9-]{0,39}$/;
export const FEEDBACK_REMEMBERED_SUBMISSIONS = 1000;
export const FEEDBACK_TRACKED_SENDERS = 10_000;
const MS_PER_SECOND = 1000;

export interface FeedbackServiceOptions {
  readonly delivery: FeedbackDelivery | null; // null = feedback is off
  readonly productKey: string;
  readonly now: () => number; // milliseconds
  readonly newId: () => string; // random and unguessable, e.g. a uuid
  readonly rateLimit?: FeedbackRateLimit;
}

export interface FeedbackService {
  /** `sender`: the signed-in user's details from the host, if reports may carry them. */
  status(sender?: FeedbackSender | null): FeedbackStatus;
  /**
   * Counts one attempt by this user and throws `rate_limited` when there are too many, or `disabled`. Call it before
   * reading the request body, so a refused request costs nothing.
   */
  admit(userId: string): void;
  /** `userId` and `sender` come from the host's session, never from the request. */
  submit(userId: string, body: unknown, sender?: FeedbackSender | null): Promise<FeedbackResult>;
}

export function createFeedbackService(options: FeedbackServiceOptions): FeedbackService {
  const { delivery, productKey, now, newId } = options;
  if (!FEEDBACK_PRODUCT_KEY_PATTERN.test(productKey)) throw new Error('invalid feedback product key');
  const limit = options.rateLimit ?? DEFAULT_FEEDBACK_RATE_LIMIT;
  const attempts = new Map<string, number[]>(); // least recently seen sender first
  // One entry per (user, submission id): the answer, or the delivery still under way. Failures are forgotten.
  const submissions = new Map<string, Promise<FeedbackResult>>();

  const requireDelivery = (): FeedbackDelivery => {
    if (delivery === null) throw new FeedbackError('disabled');
    return delivery;
  };

  const evictOldest = (map: Map<string, unknown>, max: number): void => {
    for (const key of map.keys()) {
      if (map.size <= max) return;
      map.delete(key);
    }
  };

  // Only a report the server files itself carries a sender: a prefilled link would put it in an address.
  const senderFor = (sender: FeedbackSender | null | undefined): FeedbackSender | null =>
    delivery?.mode === 'direct' ? cleanSender(sender) : null;

  return {
    status(sender) {
      const shown = senderFor(sender);
      return { mode: delivery?.mode ?? 'off', ...(shown === null ? {} : { sender: shown }) };
    },

    admit(userId) {
      requireDelivery();
      const time = now();
      const recent = (attempts.get(userId) ?? []).filter((at) => time - at < limit.windowMs);
      attempts.delete(userId);
      const oldest = recent[0];
      if (recent.length >= limit.max && oldest !== undefined) {
        attempts.set(userId, recent);
        const retryAfterSeconds = Math.max(1, Math.ceil((oldest + limit.windowMs - time) / MS_PER_SECOND));
        throw new FeedbackError('rate_limited', { retryAfterSeconds });
      }
      attempts.set(userId, [...recent, time]);
      evictOldest(attempts, FEEDBACK_TRACKED_SENDERS);
    },

    async submit(userId, body, sender) {
      const target = requireDelivery();
      const report = parseFeedbackRequest(body, { productKey, newId, sender: senderFor(sender) });
      const key = `${userId}\n${report.submissionId}`;
      const known = submissions.get(key);
      if (known !== undefined) return known;
      const started = Promise.resolve()
        .then(() => target.deliver(report))
        .catch(() => {
          submissions.delete(key); // the same id may be tried again
          throw new FeedbackError('delivery_failed');
        });
      submissions.set(key, started);
      evictOldest(submissions, FEEDBACK_REMEMBERED_SUBMISSIONS);
      return started;
    },
  };
}
