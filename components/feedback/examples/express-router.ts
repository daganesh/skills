// Wiring for an Express 5 app. Adapt `userIdOf` to your session and the error bodies to your API.
import { randomUUID } from 'node:crypto';
import express from 'express';
import type { ErrorRequestHandler, Request, RequestHandler, Router } from 'express';
import { createGitHubFeedbackDelivery, readFeedbackEnv } from '../src/server/infra/feedback/index.ts';
import { FEEDBACK_LIMITS, FeedbackError, createFeedbackService } from '../src/server/services/feedback/index.ts';
import type { FeedbackDelivery, FeedbackLogger, FeedbackSender } from '../src/server/services/feedback/index.ts';

export interface FeedbackRouterOptions {
  readonly productKey: string; // lower-case letters, digits and `-`
  readonly publicOrigin: string; // your site's origin, for the cross-site check
  /** The signed-in browser user, from your session. Return null for anyone else, API tokens included. */
  readonly userIdOf: (req: Request) => string | null;
  /**
   * That user's name and email, from your session or user store, never from the request body, query or headers the
   * browser controls. Leave it out and reports never carry them.
   */
  readonly senderOf?: (req: Request) => FeedbackSender | null;
  readonly env?: Readonly<Record<string, string | undefined>>;
  readonly delivery?: FeedbackDelivery | null; // replaces the one built from `env`
  readonly logger?: FeedbackLogger;
}

const STATUS: Readonly<Record<FeedbackError['code'], number>> = {
  disabled: 404,
  invalid: 400,
  rate_limited: 429,
  delivery_failed: 503,
};

function deliveryFromEnv(options: FeedbackRouterOptions): FeedbackDelivery | null {
  const env = readFeedbackEnv(options.env ?? process.env);
  if (env.problems.length > 0) throw new Error(env.problems.join('; '));
  for (const warning of env.warnings) options.logger?.warn(warning);
  if (env.github === null) return null;
  return createGitHubFeedbackDelivery({ ...env.github, ...(options.logger ? { logger: options.logger } : {}) });
}

/** Mount it BEFORE any app-wide body parser: `app.use('/api/feedback', feedbackRouter({ ... }))`. */
export function feedbackRouter(options: FeedbackRouterOptions): Router {
  const service = createFeedbackService({
    delivery: options.delivery === undefined ? deliveryFromEnv(options) : options.delivery,
    productKey: options.productKey,
    now: Date.now,
    newId: randomUUID,
  });
  const userOf = (req: Request): string => options.userIdOf(req) ?? '';
  const senderOf = (req: Request): FeedbackSender | null => options.senderOf?.(req) ?? null;
  const signedIn: RequestHandler = (req, res, next) => {
    if (options.userIdOf(req) === null) res.status(401).json({ error: 'sign_in' });
    else next();
  };
  const sameOrigin: RequestHandler = (req, res, next) => {
    if (req.get('Origin') !== options.publicOrigin) res.status(403).json({ error: 'origin' });
    else next();
  };
  const admit: RequestHandler = (req, _res, next) => {
    service.admit(userOf(req)); // before the body is read
    next();
  };
  const errors: ErrorRequestHandler = (err, _req, res, next) => {
    if (err instanceof FeedbackError) {
      if (err.retryAfterSeconds !== null) res.set('Retry-After', String(err.retryAfterSeconds));
      res.status(STATUS[err.code]).json({ error: err.code, issues: err.issues });
      return;
    }
    const status = (err as { status?: unknown }).status; // body parser: 400 or 413
    if (status === 400 || status === 413) res.status(status).json({ error: 'invalid' });
    else next(err);
  };

  const router = express.Router();
  router.get('/', signedIn, (req, res) => {
    res.set('Cache-Control', 'no-store'); // it can hold the user's name and email
    res.json(service.status(senderOf(req)));
  });
  router.post(
    '/',
    signedIn,
    sameOrigin,
    admit,
    express.json({ limit: FEEDBACK_LIMITS.requestMaxBytes }),
    async (req, res) => {
      res.json(await service.submit(userOf(req), req.body, senderOf(req)));
    },
  );
  router.use(errors);
  return router;
}
