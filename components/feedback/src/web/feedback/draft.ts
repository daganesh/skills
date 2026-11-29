import { FEEDBACK_DEFAULT_SEVERITY, FEEDBACK_TYPES } from './contract.ts';
import type { FeedbackSeverity, FeedbackType } from './contract.ts';

/** What the user typed. It outlives the dialog until it is sent, and keeps one id so a retry cannot file it twice. */
export interface FeedbackDraft {
  readonly id: string;
  readonly type: FeedbackType;
  readonly severity: FeedbackSeverity;
  readonly title: string;
  readonly description: string;
  readonly includeSender: boolean | null; // null: the user has not chosen, so the configured default applies
}

/** A uuid, also on plain http where `crypto.randomUUID` is missing. */
export function newSubmissionId(): string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function emptyDraft(): FeedbackDraft {
  return {
    id: newSubmissionId(),
    type: FEEDBACK_TYPES[0],
    severity: FEEDBACK_DEFAULT_SEVERITY,
    title: '',
    description: '',
    includeSender: null,
  };
}
