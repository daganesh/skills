// Public surface of the web side of the feedback component. Import `feedback.css` once in your entry point.
export * from './contract.ts';
export * from './strings.ts';
export { FeedbackProvider, useFeedback } from './FeedbackProvider.tsx';
export type { FeedbackConfig, FeedbackControl } from './FeedbackProvider.tsx';
export { FeedbackSendError, createFeedbackTransport } from './transport.ts';
export type { FeedbackFailure, FeedbackTransport } from './transport.ts';
export { FEEDBACK_REDACT_SELECTOR, captureScreenshot } from './capture.ts';
export { prepareImage } from './images.ts';
