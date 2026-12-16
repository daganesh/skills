import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { captureScreenshot } from './capture.ts';
import type { CaptureOptions } from './capture.ts';
import type { FeedbackMode, FeedbackRequest, FeedbackResult, FeedbackSender, FeedbackStatus } from './contract.ts';
import { emptyDraft } from './draft.ts';
import type { FeedbackDraft } from './draft.ts';
import { FeedbackDialog } from './FeedbackDialog.tsx';
import { prepareImage } from './images.ts';
import type { FeedbackStrings } from './strings.ts';
import { collectSystemInfo } from './system-info.ts';
import { createFeedbackTransport } from './transport.ts';

export interface FeedbackConfig {
  /** The server route: `GET` answers the status, `POST` takes a report. Same origin, with the session cookie. */
  readonly endpoint: string;
  readonly strings: FeedbackStrings;
  /** Extra elements to leave out of screenshots (a CSS selector). */
  readonly redactSelector?: string;
  /** Extra system info, such as the app version. Shown to the user before sending. */
  readonly systemInfo?: () => Readonly<Record<string, string>>;
  /**
   * Whether "include my name and email" starts ticked. Default: false (the user opts in). A pre-ticked box is not valid
   * consent under some privacy laws, such as the GDPR: set it only if you have another basis for collecting them.
   */
  readonly includeSenderByDefault?: boolean;
  // Replaceable for tests or another transport.
  readonly fetch?: typeof fetch;
  readonly captureScreenshot?: (options: CaptureOptions) => Promise<string | null>;
  readonly prepareImage?: (file: Blob) => Promise<string | null>;
}

export interface FeedbackControl {
  /** False until the server says feedback is set up; show no entry point while false. */
  readonly available: boolean;
  /** Takes the screenshot, then opens the form. Focus returns to whatever had it when this was called. */
  open(): void;
}

/** The form does not wait longer than this for the user's details; without them it offers to send none. */
export const STATUS_REFRESH_TIMEOUT_MS = 3000;

const NO_FEEDBACK: FeedbackControl = { available: false, open: () => undefined };
const FeedbackContext = createContext<FeedbackControl>(NO_FEEDBACK);

export function useFeedback(): FeedbackControl {
  return useContext(FeedbackContext);
}

/** Two frames: what the click closed (a menu) is gone from the screen before it is drawn. */
const nextPaint = (): Promise<void> =>
  new Promise((resolve) => {
    if (typeof requestAnimationFrame !== 'function') setTimeout(resolve, 0);
    else requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  });

interface Opened {
  readonly screenshot: string | null;
  readonly systemInfo: Record<string, string>;
  readonly sender: FeedbackSender | null;
}

/** The status as it is now, or null when it does not come in time. */
function currentStatus(request: Promise<FeedbackStatus>): Promise<FeedbackStatus | null> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const tooSlow = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), STATUS_REFRESH_TIMEOUT_MS);
  });
  return Promise.race([request.catch(() => null), tooSlow]).finally(() => clearTimeout(timer));
}

export function FeedbackProvider(props: { config: FeedbackConfig; children: ReactNode }) {
  const { config } = props;
  const { endpoint, strings } = config;
  const latest = useRef(config);
  latest.current = config;
  const transport = useMemo(
    () => createFeedbackTransport(endpoint, (input, init) => (latest.current.fetch ?? globalThis.fetch)(input, init)),
    [endpoint],
  );
  const [mode, setMode] = useState<FeedbackMode>('off');
  const [capturing, setCapturing] = useState(false);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [draft, setDraft] = useState<FeedbackDraft>(emptyDraft);
  const busy = useRef(false); // from the click until the form is closed
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    let current = true;
    transport.status().then(
      (status) => {
        if (current) setMode(status.mode);
      },
      () => undefined, // no status, no entry point
    );
    return () => {
      current = false;
    };
  }, [transport]);

  const open = useCallback((): void => {
    if (mode === 'off' || busy.current) return;
    busy.current = true;
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const run = async (): Promise<void> => {
      const { systemInfo, redactSelector, captureScreenshot: capture = captureScreenshot } = latest.current;
      const info = collectSystemInfo(systemInfo?.());
      // Asked again, so that the form shows the name and email the server would attach now.
      const refreshed = currentStatus(transport.status());
      let screenshot: string | null = null;
      if (mode === 'direct') {
        setCapturing(true);
        await nextPaint();
        screenshot = await capture({ redactSelector }).catch(() => null);
      }
      const status = await refreshed;
      setCapturing(false);
      if (status !== null) setMode(status.mode);
      if (status?.mode === 'off') busy.current = false;
      else setOpened({ screenshot, systemInfo: info, sender: status?.sender ?? null });
    };
    void run();
  }, [mode, transport]);

  const close = useCallback((): void => {
    busy.current = false;
    setOpened(null);
  }, []);

  // After the form is gone, not before: a modal dialog keeps focus inside itself while it is open.
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && opened === null && opener.current?.isConnected === true) opener.current.focus();
    wasOpen.current = opened !== null;
  }, [opened]);

  const send = useCallback(
    async (request: FeedbackRequest): Promise<FeedbackResult> => {
      const result = await transport.send(request);
      // Cleared here, not in the form, which may have been closed while sending.
      setDraft((current) => (current.id === request.id ? emptyDraft() : current));
      return result;
    },
    [transport],
  );

  const prepare = useCallback((file: Blob) => (latest.current.prepareImage ?? prepareImage)(file), []);

  const control = useMemo<FeedbackControl>(() => ({ available: mode !== 'off', open }), [mode, open]);

  return (
    <FeedbackContext.Provider value={control}>
      {props.children}
      {capturing ? (
        <p role="status" className="fbk-capturing" data-feedback-redact="">
          {strings.capturing}
        </p>
      ) : null}
      {opened === null || mode === 'off' ? null : (
        <FeedbackDialog
          strings={strings}
          mode={mode}
          draft={draft}
          onDraft={setDraft}
          screenshot={opened.screenshot}
          systemInfo={opened.systemInfo}
          sender={opened.sender}
          includeSenderByDefault={config.includeSenderByDefault === true}
          prepareImage={prepare}
          send={send}
          onClose={close}
        />
      )}
    </FeedbackContext.Provider>
  );
}
