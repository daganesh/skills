import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { FEEDBACK_IMAGE_TYPES, FEEDBACK_LIMITS, FEEDBACK_SEVERITIES, FEEDBACK_TYPES } from './contract.ts';
import type { FeedbackRequest, FeedbackResult, FeedbackSender, FeedbackSeverity } from './contract.ts';
import type { FeedbackDraft } from './draft.ts';
import { fillText } from './strings.ts';
import type { FeedbackStrings } from './strings.ts';
import { withoutIds } from './system-info.ts';
import { FeedbackSendError } from './transport.ts';

export interface FeedbackDialogProps {
  readonly strings: FeedbackStrings;
  readonly mode: 'direct' | 'link';
  readonly draft: FeedbackDraft;
  readonly onDraft: (draft: FeedbackDraft) => void;
  readonly screenshot: string | null; // taken before this dialog opened
  readonly systemInfo: Readonly<Record<string, string>>;
  readonly sender: FeedbackSender | null; // what the server would attach; null = it offers nothing
  readonly includeSenderByDefault: boolean;
  readonly prepareImage: (file: Blob) => Promise<string | null>;
  readonly send: (request: FeedbackRequest) => Promise<FeedbackResult>;
  readonly onClose: () => void;
}

interface Attachment {
  readonly key: number;
  readonly url: string; // a data URL: shown as a preview and sent
}

const base64Of = (url: string): string => url.slice(url.indexOf(',') + 1);

function failureText(strings: FeedbackStrings, error: unknown): string {
  if (!(error instanceof FeedbackSendError)) return strings.errorUnavailable;
  switch (error.reason) {
    case 'network':
      return strings.errorNetwork;
    case 'rate_limited':
      return fillText(strings.errorRateLimited, { minutes: Math.max(1, Math.ceil((error.retryAfterSeconds ?? 60) / 60)) });
    case 'too_large':
      return strings.errorTooLarge;
    case 'invalid':
      return strings.errorInvalid;
    case 'signed_out':
      return strings.errorSignedOut;
    case 'unavailable':
      return strings.errorUnavailable;
  }
}

function RemoveIcon() {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true" focusable="false">
      <path d="M6 6l12 12M18 6L6 18" />
    </svg>
  );
}

export function FeedbackDialog(props: FeedbackDialogProps) {
  const { strings, mode, draft, onDraft, systemInfo, prepareImage, send, onClose } = props;
  const [screenshot, setScreenshot] = useState(props.screenshot);
  const [attachments, setAttachments] = useState<readonly Attachment[]>([]);
  const [processing, setProcessing] = useState(0);
  const [imageProblem, setImageProblem] = useState('');
  const [includeInfo, setIncludeInfo] = useState(true);
  const [missing, setMissing] = useState({ title: false, description: false });
  const [sending, setSending] = useState(false);
  const [failure, setFailure] = useState('');
  const [result, setResult] = useState<FeedbackResult | null>(null);
  const id = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleRef = useRef<HTMLInputElement>(null);
  const descriptionRef = useRef<HTMLTextAreaElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const chooseRef = useRef<HTMLButtonElement>(null);
  const removed = useRef(false); // a remove button is gone: move focus to a control that stays
  const resultRef = useRef<HTMLParagraphElement>(null);
  const taken = useRef(0); // images added or being prepared
  const nextKey = useRef(0);
  const direct = mode === 'direct';
  const sender = direct ? props.sender : null; // a link never carries the name or email
  const includeSender = sender !== null && (draft.includeSender ?? props.includeSenderByDefault);
  const sentInfo = includeSender ? systemInfo : withoutIds(systemInfo); // shown and sent

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog === null) return undefined;
    // A modal dialog makes the page behind it inert and keeps focus inside.
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
    titleRef.current?.focus();
    return () => {
      if (typeof dialog.close === 'function') dialog.close();
    };
  }, []);

  useEffect(() => {
    if (result !== null) resultRef.current?.focus();
  }, [result]);

  useEffect(() => {
    if (!removed.current) return;
    removed.current = false;
    chooseRef.current?.focus();
  }, [screenshot, attachments]);

  const addFiles = useCallback(
    async (files: readonly File[]): Promise<void> => {
      setImageProblem('');
      const room = FEEDBACK_LIMITS.attachmentsMax - taken.current;
      if (files.length > room) setImageProblem(fillText(strings.imagesTooMany, { max: FEEDBACK_LIMITS.attachmentsMax }));
      const accepted = files.slice(0, Math.max(0, room));
      taken.current += accepted.length;
      setProcessing((count) => count + accepted.length);
      for (const file of accepted) {
        const url = await prepareImage(file).catch(() => null);
        if (url === null) {
          taken.current -= 1;
          setImageProblem(strings.imageRejected);
        } else {
          const key = (nextKey.current += 1);
          setAttachments((current) => [...current, { key, url }]);
        }
        setProcessing((count) => count - 1);
      }
    },
    [prepareImage, strings],
  );

  const open = result === null;
  useEffect(() => {
    if (!direct || !open) return undefined;
    // On the document: a paste can land on the dialog itself as well as in one of its fields.
    const onPaste = (event: ClipboardEvent): void => {
      const files = [...(event.clipboardData?.files ?? [])].filter((file) => file.type.startsWith('image/'));
      if (files.length === 0) return; // text pastes into the field as usual
      event.preventDefault();
      void addFiles(files);
    };
    document.addEventListener('paste', onPaste);
    return () => document.removeEventListener('paste', onPaste);
  }, [addFiles, direct, open]);

  const remove = (key: number): void => {
    taken.current -= 1;
    removed.current = true;
    setImageProblem('');
    setAttachments((current) => current.filter((item) => item.key !== key));
  };

  const removeScreenshot = (): void => {
    removed.current = true;
    setScreenshot(null);
  };

  const submit = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    if (sending || processing > 0) return;
    const empty = { title: draft.title.trim() === '', description: draft.description.trim() === '' };
    setMissing(empty);
    if (empty.title) titleRef.current?.focus();
    else if (empty.description) descriptionRef.current?.focus();
    if (empty.title || empty.description) return;
    setSending(true);
    setFailure('');
    try {
      setResult(
        await send({
          id: draft.id,
          type: draft.type,
          ...(draft.type === 'bug' ? { severity: draft.severity } : {}),
          title: draft.title,
          description: draft.description,
          ...(direct && screenshot !== null ? { screenshot: { data: base64Of(screenshot) } } : {}),
          ...(direct && attachments.length > 0 ? { images: attachments.map(({ url }) => ({ data: base64Of(url) })) } : {}),
          ...(includeInfo ? { systemInfo: { ...sentInfo } } : {}),
          ...(sender === null ? {} : { includeSender }), // the choice only: the server has the values
        }),
      );
    } catch (error) {
      setFailure(failureText(strings, error)); // everything typed stays as it is
    } finally {
      setSending(false);
    }
  };

  const onKeyDown = (event: KeyboardEvent): void => {
    if (event.key !== 'Escape' || event.nativeEvent.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    onClose();
  };

  const fieldError = (name: 'title' | 'description', message: string) =>
    missing[name] ? (
      <p id={`${id}-${name}-error`} className="fbk-error">
        {message}
      </p>
    ) : null;

  return (
    <dialog
      ref={dialogRef}
      className="fbk-dialog"
      aria-modal="true"
      aria-labelledby={`${id}-heading`}
      data-feedback-redact=""
      onKeyDown={onKeyDown}
      // A file picker that is dismissed also sends `cancel`, which must not close the form.
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return;
        event.preventDefault();
        onClose();
      }}
      onClose={(event) => {
        if (event.target === event.currentTarget && !event.currentTarget.open) onClose();
      }}
    >
      <div className="fbk-header">
        <h2 id={`${id}-heading`} className="fbk-heading">
          {strings.title}
        </h2>
        <button type="button" className="fbk-icon-button" aria-label={strings.close} onClick={onClose}>
          <RemoveIcon />
        </button>
      </div>

      {result !== null ? (
        <div className="fbk-body">
          <p ref={resultRef} tabIndex={-1} role="status" className="fbk-result">
            {result.mode === 'direct' ? strings.sent : strings.linkReady}
          </p>
          {result.mode === 'direct' && result.imagesFailed > 0 ? (
            <p className="fbk-warning">{fillText(strings.sentImagesFailed, { count: result.imagesFailed })}</p>
          ) : null}
          <div className="fbk-actions">
            {result.mode === 'link' ? (
              <a className="fbk-button fbk-button-primary" href={result.url} target="_blank" rel="noopener noreferrer">
                {strings.openLink}
              </a>
            ) : null}
            <button type="button" className="fbk-button" onClick={onClose}>
              {strings.close}
            </button>
          </div>
        </div>
      ) : (
        <form className="fbk-body" noValidate onSubmit={(event) => void submit(event)}>
          <fieldset className="fbk-types">
            <legend className="fbk-label">{strings.typeLegend}</legend>
            {FEEDBACK_TYPES.map((type) => (
              <label key={type} className="fbk-choice">
                <input
                  type="radio"
                  name={`${id}-type`}
                  value={type}
                  checked={draft.type === type}
                  onChange={() => onDraft({ ...draft, type })}
                />
                <span>{strings.types[type]}</span>
              </label>
            ))}
          </fieldset>

          <div className="fbk-field">
            <label htmlFor={`${id}-title`} className="fbk-label">
              {strings.titleLabel}
            </label>
            <input
              ref={titleRef}
              id={`${id}-title`}
              className="fbk-input"
              required
              maxLength={FEEDBACK_LIMITS.titleMaxLength}
              value={draft.title}
              aria-invalid={missing.title || undefined}
              aria-describedby={missing.title ? `${id}-title-error` : undefined}
              onChange={(event) => {
                setMissing((current) => ({ ...current, title: false }));
                onDraft({ ...draft, title: event.target.value });
              }}
            />
            {fieldError('title', strings.titleRequired)}
          </div>

          <div className="fbk-field">
            <label htmlFor={`${id}-description`} className="fbk-label">
              {strings.descriptionLabel}
            </label>
            <textarea
              ref={descriptionRef}
              id={`${id}-description`}
              className="fbk-input fbk-textarea"
              required
              rows={5}
              maxLength={FEEDBACK_LIMITS.descriptionMaxLength}
              value={draft.description}
              aria-invalid={missing.description || undefined}
              aria-describedby={
                [draft.type === 'bug' ? `${id}-bug-hint` : '', missing.description ? `${id}-description-error` : '']
                  .filter(Boolean)
                  .join(' ') || undefined
              }
              onChange={(event) => {
                setMissing((current) => ({ ...current, description: false }));
                onDraft({ ...draft, description: event.target.value });
              }}
            />
            {draft.type === 'bug' ? (
              <p id={`${id}-bug-hint`} className="fbk-hint">
                {strings.bugHint}
              </p>
            ) : null}
            {fieldError('description', strings.descriptionRequired)}
          </div>

          {draft.type === 'bug' ? (
            <div className="fbk-field">
              <label htmlFor={`${id}-severity`} className="fbk-label">
                {strings.severityLabel}
              </label>
              <select
                id={`${id}-severity`}
                className="fbk-input"
                value={draft.severity}
                onChange={(event) => onDraft({ ...draft, severity: event.target.value as FeedbackSeverity })}
              >
                {FEEDBACK_SEVERITIES.map((severity) => (
                  <option key={severity} value={severity}>
                    {strings.severities[severity]}
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          {direct ? (
            <>
              <section className="fbk-section" aria-labelledby={`${id}-shot`}>
                <h3 id={`${id}-shot`} className="fbk-label">
                  {strings.screenshotHeading}
                </h3>
                {screenshot !== null ? (
                  <>
                    <img className="fbk-screenshot" src={screenshot} alt={strings.screenshotAlt} />
                    <button type="button" className="fbk-button" onClick={removeScreenshot}>
                      {strings.screenshotRemove}
                    </button>
                  </>
                ) : (
                  <p className="fbk-hint" role="status">
                    {props.screenshot === null ? strings.screenshotFailed : strings.screenshotRemoved}
                  </p>
                )}
              </section>

              <section className="fbk-section" aria-labelledby={`${id}-images`}>
                <h3 id={`${id}-images`} className="fbk-label">
                  {strings.imagesHeading}
                </h3>
                <p className="fbk-hint">{fillText(strings.imagesHint, { max: FEEDBACK_LIMITS.attachmentsMax })}</p>
                {attachments.length > 0 ? (
                  <ul className="fbk-images">
                    {attachments.map((item, index) => (
                      <li key={item.key} className="fbk-image">
                        <img src={item.url} alt={fillText(strings.imageAlt, { number: index + 1 })} />
                        <button
                          type="button"
                          className="fbk-icon-button"
                          aria-label={fillText(strings.imageRemove, { number: index + 1 })}
                          onClick={() => remove(item.key)}
                        >
                          <RemoveIcon />
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : null}
                <div>
                  <button
                    ref={chooseRef}
                    type="button"
                    className="fbk-button"
                    disabled={attachments.length + processing >= FEEDBACK_LIMITS.attachmentsMax}
                    onClick={() => fileRef.current?.click()}
                  >
                    {strings.imagesChoose}
                  </button>
                  <input
                    ref={fileRef}
                    type="file"
                    hidden
                    multiple
                    accept={FEEDBACK_IMAGE_TYPES.join(',')}
                    onChange={(event) => {
                      const files = [...(event.target.files ?? [])];
                      event.target.value = ''; // the same file can be chosen again
                      void addFiles(files);
                    }}
                  />
                </div>
                {processing > 0 ? (
                  <p className="fbk-hint" role="status">
                    {strings.imagesProcessing}
                  </p>
                ) : null}
                {imageProblem !== '' ? (
                  <p className="fbk-error" role="alert">
                    {imageProblem}
                  </p>
                ) : null}
              </section>
            </>
          ) : (
            <p className="fbk-hint">{strings.linkNote}</p>
          )}

          {sender !== null ? (
            <section className="fbk-section">
              <label className="fbk-choice">
                <input
                  type="checkbox"
                  checked={includeSender}
                  aria-describedby={`${id}-sender ${id}-sender-note`}
                  onChange={(event) => onDraft({ ...draft, includeSender: event.target.checked })}
                />
                <span>{strings.senderInclude}</span>
              </label>
              <dl id={`${id}-sender`} className="fbk-details">
                {sender.name !== '' ? (
                  <div>
                    <dt>{strings.senderName}</dt>
                    <dd>{sender.name}</dd>
                  </div>
                ) : null}
                {sender.email !== '' ? (
                  <div>
                    <dt>{strings.senderEmail}</dt>
                    <dd>{sender.email}</dd>
                  </div>
                ) : null}
              </dl>
              <p id={`${id}-sender-note`} className="fbk-hint">
                {strings.senderNote}
              </p>
            </section>
          ) : null}

          <section className="fbk-section">
            <label className="fbk-choice">
              <input type="checkbox" checked={includeInfo} onChange={(event) => setIncludeInfo(event.target.checked)} />
              <span>{strings.systemInfoInclude}</span>
            </label>
            {includeInfo ? (
              <details className="fbk-info">
                <summary>{strings.systemInfoDetails}</summary>
                <dl className="fbk-details">
                  {Object.entries(sentInfo).map(([name, value]) => (
                    <div key={name}>
                      <dt>{name}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
              </details>
            ) : null}
          </section>

          <p className="fbk-hint">{strings.privacyNote}</p>
          <p className="fbk-error" role="alert">
            {failure}
          </p>
          <div className="fbk-actions">
            <button type="button" className="fbk-button" onClick={onClose}>
              {strings.cancel}
            </button>
            <button type="submit" className="fbk-button fbk-button-primary" disabled={sending || processing > 0} aria-busy={sending || undefined}>
              {sending ? strings.sending : strings.send}
            </button>
          </div>
        </form>
      )}
    </dialog>
  );
}
