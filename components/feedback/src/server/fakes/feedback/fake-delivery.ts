// In-memory delivery for tests and mock mode: it keeps the reports and calls nothing.
import type { FeedbackDelivery, FeedbackReport } from '../../ports/feedback/index.ts';

export const FAKE_FEEDBACK_LINK = 'https://example.com/feedback/new';

export class FakeFeedbackDelivery implements FeedbackDelivery {
  readonly mode: FeedbackDelivery['mode'];
  readonly reports: FeedbackReport[] = [];
  /** While true, `deliver` rejects and keeps nothing. */
  failing = false;

  constructor(mode: FeedbackDelivery['mode'] = 'direct') {
    this.mode = mode;
  }

  async deliver(report: FeedbackReport): ReturnType<FeedbackDelivery['deliver']> {
    if (this.failing) throw new Error('fake feedback delivery failed');
    this.reports.push(report);
    return this.mode === 'direct' ? { mode: 'direct', imagesFailed: 0 } : { mode: 'link', url: FAKE_FEEDBACK_LINK };
  }
}
