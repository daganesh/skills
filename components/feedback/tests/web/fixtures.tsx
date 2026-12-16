// Fixtures of the feedback component's own tests: they import nothing from the host app.
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, vi } from 'vitest';
import { FeedbackProvider, useFeedback } from '../../src/web/feedback/index.ts';
import type { FeedbackConfig, FeedbackStrings } from '../../src/web/feedback/index.ts';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

export const ENDPOINT = '/feedback-endpoint';

export const STRINGS: FeedbackStrings = {
  title: 'Send feedback',
  close: 'Close',
  cancel: 'Cancel',
  send: 'Send',
  sending: 'Sending',
  typeLegend: 'Type',
  types: { bug: 'Bug', requirement: 'Requirement', other: 'Other' },
  titleLabel: 'Title',
  descriptionLabel: 'Description',
  bugHint: 'Steps to reproduce',
  severityLabel: 'Severity',
  severities: { critical: 'Critical', error: 'Error', warning: 'Warning', info: 'Minor' },
  capturing: 'Taking a screenshot',
  screenshotHeading: 'Screenshot',
  screenshotAlt: 'Screenshot preview',
  screenshotRemove: 'Remove screenshot',
  screenshotRemoved: 'Screenshot removed',
  screenshotFailed: 'No screenshot',
  imagesHeading: 'Images',
  imagesHint: 'Up to {max}',
  imagesChoose: 'Add images',
  imagesProcessing: 'Preparing',
  imageAlt: 'Image {number}',
  imageRemove: 'Remove image {number}',
  imageRejected: 'Not usable',
  imagesTooMany: 'At most {max}',
  linkNote: 'Images cannot travel with a link',
  systemInfoInclude: 'Include system info',
  systemInfoDetails: 'See what is sent',
  senderInclude: 'Include my name and email',
  senderName: 'Name',
  senderEmail: 'Email',
  senderNote: 'Stored privately',
  privacyNote: 'No secrets please',
  titleRequired: 'Title needed',
  descriptionRequired: 'Description needed',
  errorNetwork: 'No connection',
  errorRateLimited: 'Wait {minutes} min',
  errorTooLarge: 'Too large',
  errorInvalid: 'Not accepted',
  errorSignedOut: 'Signed out',
  errorUnavailable: 'Not sent',
  sent: 'Sent, thank you',
  sentImagesFailed: '{count} image(s) lost',
  linkReady: 'Open the issue',
  openLink: 'Open on GitHub',
};

export const SHOT = 'data:image/webp;base64,c2hvdA==';

export const json = (status: number, body: unknown, headers: Record<string, string> = {}): Response =>
  new Response(JSON.stringify(body), { status, headers });

export interface Sent {
  readonly url: string;
  readonly init: RequestInit;
  readonly body: Record<string, unknown>;
}

export interface SetupOptions {
  readonly mode?: string;
  /** The sender the status offers; read on every status request. */
  readonly sender?: () => unknown;
  readonly status?: () => Promise<Response>;
  /** Answers the POSTs in turn; the last one repeats. */
  readonly replies?: (() => Promise<Response>)[];
  readonly config?: Partial<FeedbackConfig>;
}

function Opener() {
  const feedback = useFeedback();
  if (!feedback.available) return <p>unavailable</p>;
  return (
    <button
      type="button"
      onClick={(event) => {
        event.currentTarget.focus();
        feedback.open();
      }}
    >
      Open feedback
    </button>
  );
}

export function setup(options: SetupOptions = {}) {
  const posts: Sent[] = [];
  const gets: string[] = [];
  const replies = options.replies ?? [async () => json(200, { mode: 'direct', imagesFailed: 0 })];
  const fetchStub = (async (input: string | URL | Request, init: RequestInit = {}) => {
    if (init.method !== 'POST') {
      gets.push(String(input));
      if (options.status !== undefined) return options.status();
      const sender = options.sender?.();
      return json(200, { mode: options.mode ?? 'direct', ...(sender === undefined ? {} : { sender }) });
    }
    posts.push({ url: String(input), init, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    return (replies[Math.min(posts.length, replies.length) - 1] as () => Promise<Response>)();
  }) as typeof fetch;
  const dialogsAtCapture: number[] = [];
  const capture = vi.fn(async () => {
    dialogsAtCapture.push(document.querySelectorAll('dialog').length);
    return SHOT as string | null;
  });
  const prepare = vi.fn(async (file: Blob) =>
    file.type === 'image/png' ? `data:image/webp;base64,${btoa((file as File).name)}` : null,
  );
  const view = render(
    <FeedbackProvider
      config={{
        endpoint: ENDPOINT,
        strings: STRINGS,
        fetch: fetchStub,
        captureScreenshot: capture,
        prepareImage: prepare,
        ...options.config,
      }}
    >
      <Opener />
    </FeedbackProvider>,
  );
  return { ...view, posts, gets, capture, prepare, dialogsAtCapture };
}

export async function openForm(): Promise<HTMLElement> {
  fireEvent.click(await screen.findByRole('button', { name: 'Open feedback' }));
  return screen.findByRole('dialog', { name: 'Send feedback' });
}

export const type = (label: string, value: string): void => {
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
};

export function fill(title = 'Broken', description = 'It does not work'): void {
  type('Title', title);
  type('Description', description);
}

export const submit = async (): Promise<void> => {
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
  });
};

export const png = (name: string): File => new File(['x'], name, { type: 'image/png' });

export async function paste(files: File[]): Promise<boolean> {
  const event = new Event('paste', { bubbles: true, cancelable: true });
  Object.defineProperty(event, 'clipboardData', { value: { files } });
  await act(async () => {
    document.activeElement?.dispatchEvent(event);
  });
  return event.defaultPrevented;
}

export async function choose(files: File[]): Promise<void> {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  await act(async () => {
    fireEvent.change(input, { target: { files } });
  });
}
