// The sender's details as a report carries them and as the form shows them: one function, so the two cannot differ.
import { FEEDBACK_LIMITS } from '../../ports/feedback/index.ts';
import type { FeedbackSender } from '../../ports/feedback/index.ts';

// Control, invisible and direction-changing characters: a display name must not hide or reorder text. The two joiners
// stay, because some scripts and emoji need them.
const INVISIBLE = /(?![\u200C\u200D])[\p{Cc}\p{Cf}]/gu;

const clean = (value: string, max: number): string =>
  value.replace(/\s+/g, ' ').replace(INVISIBLE, '').trim().slice(0, max);

/** One line each, within the limits; null when there is nothing to attach. */
export function cleanSender(sender: FeedbackSender | null | undefined): FeedbackSender | null {
  if (sender === null || sender === undefined) return null;
  const name = clean(sender.name, FEEDBACK_LIMITS.senderNameMaxLength);
  const email = clean(sender.email, FEEDBACK_LIMITS.senderEmailMaxLength);
  return name === '' && email === '' ? null : { name, email };
}
