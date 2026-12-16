import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import { ApiOverview, GroupView, OperationView, ToolsView } from './ApiViews.tsx';
import { HelpContext, PageLink, useHelp } from './context.tsx';
import { Examples } from './Examples.tsx';
import { Markdown } from './Markdown.tsx';
import { parseMarkdown } from './markdown.ts';
import type { Block } from './markdown.ts';
import { listOperations, titleOf } from './openapi.ts';
import { NavTree } from './NavTree.tsx';
import { buildTree, findPage, inApi } from './tree.ts';
import type { PageNode } from './tree.ts';
import type { ApiDocument, HelpConfig } from './types.ts';

type Loaded<T> = { readonly status: 'loading' | 'failed' } | { readonly status: 'ready'; readonly value: T };

function useLoaded<T>(load: () => Promise<T>): { state: Loaded<T>; retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ load: () => Promise<T>; state: Loaded<T> } | null>(null);
  useEffect(() => {
    let current = true;
    setResult(null);
    load().then(
      (value) => current && setResult({ load, state: { status: 'ready', value } }),
      () => current && setResult({ load, state: { status: 'failed' } }),
    );
    return () => {
      current = false;
    };
  }, [load, attempt]);
  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  // A result of another loader is never shown: the page that asked for it has been left.
  return { state: result?.load === load ? result.state : { status: 'loading' }, retry };
}

function Pending(props: { state: 'loading' | 'failed'; retry: () => void }) {
  const { strings: s } = useHelp().config;
  if (props.state === 'loading') return <p role="status">{s.loading}</p>;
  return (
    <div role="alert">
      <p>{s.loadFailed}</p>
      <button type="button" className="help-button" onClick={props.retry}>
        {s.retry}
      </button>
    </div>
  );
}

function Contents(props: { nodes: readonly PageNode[]; nested?: boolean }) {
  return (
    <ul className="help-cards">
      {props.nodes.map((node) => (
        <li key={node.path}>
          <PageLink path={node.path} className="help-card">
            <span className="help-card-title">{node.title}</span>
            {node.summary === undefined ? null : <span>{node.summary}</span>}
          </PageLink>
          {props.nested === true && node.kind === 'section' ? <Contents nodes={node.children} /> : null}
        </li>
      ))}
    </ul>
  );
}

/** Scrolls to the heading named by the address once it is on the page. */
function useAnchor(hash: string, ready: boolean, path: string): void {
  useEffect(() => {
    const name = hash.replace(/^#(help-)?/, '');
    if (!ready || name === '') return;
    const target = document.getElementById(`help-${name}`);
    target?.scrollIntoView?.({ block: 'start' });
    target?.focus({ preventScroll: true });
  }, [hash, ready, path]);
}

interface Columns {
  readonly main: ReactNode;
  readonly aside: ReactNode | null;
}

function MarkdownPage(props: {
  node: Extract<PageNode, { kind: 'markdown' }>;
  doc: ApiDocument | null;
  hash: string;
  render: (columns: Columns) => ReactNode;
}) {
  const { node, doc, hash } = props;
  const { state, retry } = useLoaded(node.load);
  useAnchor(hash, state.status === 'ready', node.path);
  const blocks = useMemo<Block[]>(() => {
    if (state.status !== 'ready') return [];
    const all = parseMarkdown(state.value);
    // The page's own first title gives way to the navigation title, shown above.
    return all[0]?.kind === 'heading' && all[0].level === 1 ? all.slice(1) : all;
  }, [state]);
  const all = doc === null ? [] : listOperations(doc);
  const operations = node.operations.flatMap((id) => all.find((entry) => entry.id === id) ?? []); // in the page's order
  return props.render({
    main: state.status === 'ready' ? <Markdown blocks={blocks} /> : <Pending state={state.status} retry={retry} />,
    aside:
      doc === null || operations.length === 0
        ? null
        : operations.map((entry) => (
            <section key={entry.id}>
              <h2>{titleOf(entry)}</h2>
              <Examples doc={doc} entry={entry} />
            </section>
          )),
  });
}

export interface HelpCentreProps {
  readonly config: HelpConfig;
  /** The address below `config.basePath`, for example `guides/start`; '' is the first page. */
  readonly path: string;
  /** The address's `#anchor`, if any. */
  readonly hash?: string;
  /** Move focus to the page title on first display too (the reader arrived by in-app navigation). */
  readonly focusTitle?: boolean;
}

export function HelpCentre(props: HelpCentreProps) {
  const { config, hash = '' } = props;
  const s = config.strings;
  const path = props.path.replace(/^\/+|\/+$/g, '');
  const api = useLoaded(config.loadDocument);
  const doc = api.state.status === 'ready' ? api.state.value : null;
  const tree = useMemo(() => buildTree(config.nav, doc, s.toolsTitle), [config.nav, doc, s.toolsTitle]);
  const apiPath = useMemo(() => {
    const find = (nodes: readonly PageNode[]): string | null =>
      nodes.reduce<string | null>((found, node) => found ?? (node.kind === 'api' ? node.path : find(node.children)), null);
    return find(tree);
  }, [tree]);
  const node = path === '' ? null : findPage(tree, path);
  const [treeOpen, setTreeOpen] = useState(false);
  const treeId = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const first = useRef(props.focusTitle !== true);

  // A new page: the drawer closes and the title takes focus, so keyboard and screen-reader users start there.
  const title = path === '' ? s.title : (node?.title ?? null);
  const focused = useRef<string | null>(null);
  useEffect(() => {
    if (title === null || focused.current === path) return;
    focused.current = path;
    setTreeOpen(false);
    if (!first.current && hash === '') heading.current?.focus();
    first.current = false;
  }, [path, title, hash]);

  const escape = (event: KeyboardEvent): void => {
    if (event.key !== 'Escape' || !treeOpen) return;
    setTreeOpen(false);
    toggle.current?.focus();
  };

  const needsDocument = node === null ? inApi(tree, path) : node.kind !== 'section' && node.kind !== 'markdown';
  const waiting = path !== '' && needsDocument && api.state.status !== 'ready';

  const layout = (columns: Columns): ReactNode => (
    <>
      <div className="help-main">
        <h1 ref={heading} tabIndex={-1}>
          {title ?? (waiting ? s.title : s.notFoundTitle)}
        </h1>
        {columns.main}
      </div>
      {columns.aside === null ? null : (
        <aside className="help-aside" aria-label={s.asideLabel} tabIndex={0}>
          {columns.aside}
        </aside>
      )}
    </>
  );
  const plain = (main: ReactNode) => layout({ main, aside: null });

  let page: ReactNode;
  if (path === '') page = plain(<Contents nodes={tree} nested />);
  else if (waiting && api.state.status !== 'ready') page = plain(<Pending state={api.state.status} retry={api.retry} />);
  else if (node === null) {
    page = plain(
      <>
        <p>{s.notFoundBody}</p>
        <PageLink path="" className="help-block-link">
          {s.backHome}
        </PageLink>
      </>,
    );
  } else if (node.kind === 'markdown') {
    page = <MarkdownPage key={node.path} node={node} doc={doc} hash={hash} render={layout} />;
  } else if (node.kind === 'section') page = plain(<Contents nodes={node.children} />);
  else if (doc === null) page = plain(null);
  else if (node.kind === 'api') page = plain(<ApiOverview node={node} />);
  else if (node.kind === 'group') page = plain(<GroupView node={node} />);
  else if (node.kind === 'tools') page = plain(<ToolsView doc={doc} node={node} />);
  else {
    page = layout({
      main: <OperationView doc={doc} entry={node.entry} />,
      aside: <Examples doc={doc} entry={node.entry} />,
    });
  }

  return (
    <HelpContext.Provider value={{ config, tree, apiPath }}>
      <div className="help" onKeyDown={escape}>
        <nav className="help-tree" aria-label={s.treeLabel}>
          <button
            ref={toggle}
            type="button"
            className="help-button help-tree-toggle"
            aria-expanded={treeOpen}
            aria-controls={treeId}
            onClick={() => setTreeOpen((open) => !open)}
          >
            {treeOpen ? s.hideTree : s.showTree}
          </button>
          <div id={treeId} className="help-tree-body" data-open={treeOpen}>
            <PageLink path="" className="help-tree-home" current={path === ''} onClick={() => setTreeOpen(false)}>
              {s.title}
            </PageLink>
            <NavTree current={path} onChoose={() => setTreeOpen(false)} />
          </div>
        </nav>
        {page}
      </div>
    </HelpContext.Provider>
  );
}
