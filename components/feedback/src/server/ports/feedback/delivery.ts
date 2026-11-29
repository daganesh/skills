// Where feedback goes. The service validates a submission and hands a `FeedbackReport` to one delivery; GitHub is the
// first adapter (infra/feedback), and a database adapter can replace it without touching the form or the service.
import type { FeedbackResult, FeedbackSender, FeedbackSeverity, FeedbackType } from './contract.ts';

export type FeedbackImageFormat = 'png' | 'jpeg' | 'webp';

export interface FeedbackImage {
  readonly kind: 'screenshot' | 'attachment';
  readonly format: FeedbackImageFormat; // decided from the bytes
  readonly fileName: string; // chosen by the server: `<random id>.<extension>`
  readonly bytes: Uint8Array;
}

/** A validated submission. The text is the user's, unchanged: each delivery makes it safe for its own destination. */
export interface FeedbackReport {
  readonly submissionId: string; // lower-cased uuid
  readonly productKey: string;
  readonly type: FeedbackType;
  readonly severity: FeedbackSeverity | null; // bugs only
  readonly title: string; // one line
  readonly description: string;
  readonly images: readonly FeedbackImage[]; // the screenshot first
  readonly systemInfo: readonly (readonly [string, string])[];
  /**
   * Set only when the user chose to attach it, and never in `link` mode. Personal data, and the name is whatever the
   * user chose: store it privately, treat it as untrusted text and never log it.
   */
  readonly sender: FeedbackSender | null;
}

export interface FeedbackDelivery {
  /** `direct`: `deliver` files the report. `link`: it returns a link the user opens to file it. */
  readonly mode: 'direct' | 'link';
  /** Rejects when the report was not filed. The service never forwards the reason to the user. */
  deliver(report: FeedbackReport): Promise<FeedbackResult>;
}

/** The part of a logger the component uses; a structured logger with these methods fits as it is. */
export interface FeedbackLogger {
  warn(message: string, fields?: Readonly<Record<string, unknown>>): void;
}
