import type { FeedbackSeverity, FeedbackType } from './contract.ts';

/** Every text the form shows, already translated. `{name}` placeholders are filled by the form. */
export interface FeedbackStrings {
  readonly title: string;
  readonly close: string;
  readonly cancel: string;
  readonly send: string;
  readonly sending: string;
  readonly typeLegend: string;
  readonly types: Readonly<Record<FeedbackType, string>>;
  readonly titleLabel: string;
  readonly descriptionLabel: string;
  readonly bugHint: string;
  readonly severityLabel: string;
  readonly severities: Readonly<Record<FeedbackSeverity, string>>;
  readonly capturing: string;
  readonly screenshotHeading: string;
  readonly screenshotAlt: string;
  readonly screenshotRemove: string;
  readonly screenshotRemoved: string;
  readonly screenshotFailed: string;
  readonly imagesHeading: string;
  readonly imagesHint: string; // {max}
  readonly imagesChoose: string;
  readonly imagesProcessing: string;
  readonly imageAlt: string; // {number}
  readonly imageRemove: string; // {number}
  readonly imageRejected: string;
  readonly imagesTooMany: string; // {max}
  readonly linkNote: string; // shown instead of the images when the report is filed through a link
  readonly systemInfoInclude: string;
  readonly systemInfoDetails: string;
  readonly senderInclude: string; // the checkbox
  readonly senderName: string;
  readonly senderEmail: string;
  readonly senderNote: string; // where the name and email are stored
  readonly privacyNote: string;
  readonly titleRequired: string;
  readonly descriptionRequired: string;
  readonly errorNetwork: string;
  readonly errorRateLimited: string; // {minutes}
  readonly errorTooLarge: string;
  readonly errorInvalid: string;
  readonly errorSignedOut: string;
  readonly errorUnavailable: string;
  readonly sent: string;
  readonly sentImagesFailed: string; // {count}
  readonly linkReady: string;
  readonly openLink: string;
}

export function fillText(template: string, values: Readonly<Record<string, number>>): string {
  return template.replace(/\{([A-Za-z]+)\}/g, (whole, name: string) => String(values[name] ?? whole));
}
