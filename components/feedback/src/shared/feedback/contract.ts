// The contract between the feedback form and the feedback service. Part of the standalone feedback component:
// it imports nothing, so the folder can be copied as it is.

export const FEEDBACK_TYPES = ['bug', 'requirement', 'other'] as const;
export const FEEDBACK_SEVERITIES = ['critical', 'error', 'warning', 'info'] as const;
/** `off`: not set up. `direct`: the server files the report. `link`: the user files it through a prefilled link. */
export const FEEDBACK_MODES = ['off', 'direct', 'link'] as const;
/** The only image formats accepted; the server decides the format from the bytes. */
export const FEEDBACK_IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'] as const;

export type FeedbackType = (typeof FEEDBACK_TYPES)[number];
export type FeedbackSeverity = (typeof FEEDBACK_SEVERITIES)[number];
export type FeedbackMode = (typeof FEEDBACK_MODES)[number];

/** Used for a bug sent without a severity; only a bug has one. */
export const FEEDBACK_DEFAULT_SEVERITY: FeedbackSeverity = 'error';

const IMAGE_MAX_BYTES = 1_048_576;

export const FEEDBACK_LIMITS = {
  titleMaxLength: 120,
  descriptionMaxLength: 5000,
  /** Images the user adds, besides the screenshot. */
  attachmentsMax: 4,
  /** One image, after base64 decoding. */
  imageMaxBytes: IMAGE_MAX_BYTES,
  imageMaxBase64Length: Math.ceil(IMAGE_MAX_BYTES / 3) * 4,
  systemInfoMaxKeys: 20,
  systemInfoValueMaxLength: 300,
  senderNameMaxLength: 200,
  senderEmailMaxLength: 320,
  /** The whole request body: five images in base64 plus the text. Only the feedback route accepts this much. */
  requestMaxBytes: 8_388_608,
} as const;

export const FEEDBACK_SYSTEM_INFO_KEY_PATTERN = /^[A-Za-z][A-Za-z0-9]{0,29}$/;

export interface FeedbackImageInput {
  /** The image bytes in base64, without a `data:` prefix. */
  data: string;
}

/** Who sends a report. The server's host provides it from the signed-in session; a browser can never supply it. */
export interface FeedbackSender {
  name: string;
  email: string;
}

export interface FeedbackRequest {
  /** Made by the browser. Sending the same id twice (per user) files one report. */
  id: string;
  type: FeedbackType;
  severity?: FeedbackSeverity;
  title: string;
  description: string;
  screenshot?: FeedbackImageInput;
  images?: FeedbackImageInput[];
  systemInfo?: { [key: string]: string };
  /** The user's choice to attach their name and email. Only the choice travels: the server knows the values. */
  includeSender?: boolean;
}

export interface FeedbackStatus {
  mode: FeedbackMode;
  /** The signed-in user's details, exactly as a report would carry them. Only in `direct` mode. */
  sender?: FeedbackSender;
}

/** `direct` carries no address: the destination may be private and is not the user's business. */
export type FeedbackResult = { mode: 'direct'; imagesFailed: number } | { mode: 'link'; url: string };
