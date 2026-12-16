// The server side's only import of the shared contract. If you move `shared/feedback/`, change these two paths.
export {
  FEEDBACK_DEFAULT_SEVERITY,
  FEEDBACK_LIMITS,
  FEEDBACK_SEVERITIES,
  FEEDBACK_SYSTEM_INFO_KEY_PATTERN,
  FEEDBACK_TYPES,
} from '../../../shared/feedback/index.ts';
export type {
  FeedbackMode,
  FeedbackRequest,
  FeedbackResult,
  FeedbackSender,
  FeedbackSeverity,
  FeedbackStatus,
  FeedbackType,
} from '../../../shared/feedback/index.ts';
