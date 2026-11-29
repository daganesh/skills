// The right column: example requests and payloads made from the document, and the live explorer.
import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { useHelp } from './context.tsx';
import { buildRequest, explorableOperation } from './explorer.ts';
import { bodyExamples, requestExample, sample, serverUrl, successResponse } from './openapi.ts';
import type { OperationEntry } from './openapi.ts';
import { CodeBlock } from './parts.tsx';
import { fill } from './strings.ts';
import type { ApiDocument, HelpExplorer, HelpResponse } from './types.ts';

export const OUTPUT_LIMIT = 20_000;
const json = (value: unknown): string => JSON.stringify(value, null, 2);

function shown(body: string, truncated: string): string {
  let text = body;
  try {
    text = json(JSON.parse(body));
  } catch {
    // Not JSON: shown as it came.
  }
  return text.length > OUTPUT_LIMIT ? `${text.slice(0, OUTPUT_LIMIT)}\n${truncated}` : text;
}

type Result = { readonly kind: 'none' | 'running' | 'failed' } | ({ readonly kind: 'done' } & HelpResponse);

function Explorer(props: { doc: ApiDocument; entry: OperationEntry; explorer: HelpExplorer }) {
  const { strings: s } = useHelp().config;
  const { doc, entry, explorer } = props;
  const [typed, setTyped] = useState<Readonly<Record<string, string>>>({});
  const [invalid, setInvalid] = useState<readonly string[]>([]);
  const [result, setResult] = useState<Result>({ kind: 'none' });
  const id = useId();
  const parameters = entry.operation.parameters ?? [];
  const valueOf = (name: string): string => typed[name] ?? explorer.initialValues?.[name] ?? '';

  const run = (event: FormEvent): void => {
    event.preventDefault();
    if (result.kind === 'running') return;
    const values = Object.fromEntries(parameters.map((p) => [p.name, valueOf(p.name)]));
    const built = buildRequest(doc, entry.id, explorer.allow, values);
    if (built === null) return;
    setInvalid(built.ok ? [] : built.invalid);
    if (!built.ok) return;
    setResult({ kind: 'running' });
    explorer.send(built.request).then(
      (response) => setResult({ kind: 'done', status: response.status, body: response.body }),
      () => setResult({ kind: 'failed' }),
    );
  };

  return (
    <form className="help-explorer" onSubmit={run} noValidate aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{s.explorerTitle}</h3>
      <p className="help-request">
        <span className="help-method">{entry.method}</span> <code>{serverUrl(doc) + entry.path}</code>
      </p>
      {parameters.map((parameter) => {
        const bad = invalid.includes(parameter.name);
        return (
          <label key={parameter.name} className="help-field">
            <span>{parameter.name}</span>
            <input
              value={valueOf(parameter.name)}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={bad || undefined}
              aria-describedby={bad ? `${id}-${parameter.name}` : undefined}
              onChange={(event) => setTyped({ ...typed, [parameter.name]: event.target.value })}
            />
            {bad ? (
              <span id={`${id}-${parameter.name}`} className="help-error" role="alert">
                {s.invalidValue}
              </span>
            ) : null}
          </label>
        );
      })}
      <button type="submit" className="help-button help-button-primary" disabled={result.kind === 'running'}>
        {result.kind === 'running' ? s.running : s.run}
      </button>
      <p role="status" className={result.kind === 'failed' ? 'help-error' : undefined}>
        {result.kind === 'done' ? fill(s.status, { status: result.status }) : result.kind === 'failed' ? s.requestFailed : ''}
      </p>
      {/* The answer is text: React escapes it, and nothing here reads it as HTML. */}
      {result.kind === 'done' && result.body !== '' ? <CodeBlock label={s.outputLabel} text={shown(result.body, s.truncated)} /> : null}
    </form>
  );
}

export function Examples(props: { doc: ApiDocument; entry: OperationEntry }) {
  const { config } = useHelp();
  const s = config.strings;
  const { doc, entry } = props;
  const request = requestExample(doc, entry, config.publicUrl);
  const bodies = bodyExamples(doc, entry);
  const success = successResponse(entry);
  const explorer = config.explorer;
  return (
    <>
      <h3>{s.exampleTitle}</h3>
      <CodeBlock label={s.exampleTitle} text={request.text} />
      {request.session ? <p className="help-note">{s.sessionOnly}</p> : null}
      {bodies.map((body, index) => {
        const title = bodies.length === 1 ? s.requestBodyTitle : fill(s.variant, { number: index + 1, count: bodies.length });
        return (
          <section key={index}>
            <h3>{title}</h3>
            <CodeBlock label={title} text={json(body)} />
          </section>
        );
      })}
      {success === null ? null : (
        <details>
          <summary>{fill(s.responseExample, { status: success.status })}</summary>
          <CodeBlock text={json(sample(doc, success.schema))} />
        </details>
      )}
      {explorer === undefined ? null : explorableOperation(doc, entry.id, explorer.allow) !== null ? (
        <Explorer key={entry.id} doc={doc} entry={entry} explorer={explorer} />
      ) : (
        <p className="help-note">{entry.method === 'GET' ? s.notRunRead : s.notRunWrite}</p>
      )}
    </>
  );
}
