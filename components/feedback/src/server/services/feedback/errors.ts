export type FeedbackErrorCode = 'disabled' | 'invalid' | 'rate_limited' | 'delivery_failed';

export interface FeedbackIssue {
  readonly path: string;
  readonly message: string;
}

export interface FeedbackErrorOptions {
  readonly issues?: readonly FeedbackIssue[];
  readonly retryAfterSeconds?: number;
}

/**
 * The only error the feedback service throws; the host maps `code` to its own error responses. It never carries
 * anything a delivery answered, so it is safe to log and to show.
 */
export class FeedbackError extends Error {
  override readonly name = 'FeedbackError';
  readonly code: FeedbackErrorCode;
  readonly issues: readonly FeedbackIssue[];
  readonly retryAfterSeconds: number | null;

  constructor(code: FeedbackErrorCode, options: FeedbackErrorOptions = {}) {
    super(`feedback_${code}`);
    this.code = code;
    this.issues = options.issues ?? [];
    this.retryAfterSeconds = options.retryAfterSeconds ?? null;
  }
}
