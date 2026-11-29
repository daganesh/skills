import { createContext, useContext } from 'react';
import type { MouseEvent, ReactNode } from 'react';
import { isExternal, safeHref } from './links.ts';
import type { HelpConfig, HelpLink } from './types.ts';
import type { PageNode } from './tree.ts';

export interface HelpContextValue {
  readonly config: HelpConfig;
  readonly tree: readonly PageNode[];
  /** The path of the API reference node, null without one. */
  readonly apiPath: string | null;
}

export const HelpContext = createContext<HelpContextValue | null>(null);

export function useHelp(): HelpContextValue {
  const value = useContext(HelpContext);
  if (value === null) throw new Error('HelpCentre is missing');
  return value;
}

export function pageHref(config: HelpConfig, path: string): string {
  return path === '' ? config.basePath || '/' : `${config.basePath}/${path}`;
}

/** A link to a page of the help centre or of the host app: in-app navigation on a plain click. */
export function AppLink(props: { href: string; className?: string; current?: boolean; onClick?: () => void; children: ReactNode }) {
  const { config } = useHelp();
  const click = (event: MouseEvent): void => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    props.onClick?.();
    config.navigate(props.href);
  };
  return (
    <a href={props.href} className={props.className} aria-current={props.current === true ? 'page' : undefined} onClick={click}>
      {props.children}
    </a>
  );
}

export function PageLink(props: { path: string; className?: string; current?: boolean; onClick?: () => void; children: ReactNode }) {
  const { config } = useHelp();
  const { path, ...rest } = props;
  return <AppLink {...rest} href={pageHref(config, path)} />;
}

/**
 * Where a link written in a page leads: `help:<path>` is a page of the help centre, `#anchor` stays on the page, then
 * the host decides, then web and mail addresses. Null: show the text only.
 */
export function resolveMarkdownLink(context: HelpContextValue, href: string): HelpLink | null {
  const { config } = context;
  if (href.startsWith('help:')) {
    const page = safeHref(pageHref(config, href.slice('help:'.length)));
    return page === null ? null : { href: page };
  }
  const given = href.startsWith('#') ? undefined : config.resolveLink?.(href);
  if (given === null) return null;
  const link = given ?? { href };
  const safe = safeHref(link.href);
  // A bare path written in a page is not followed: pages use `help:` links, and the host names its own pages.
  if (safe === null || (given === undefined && safe.startsWith('/'))) return null;
  return { href: safe, note: link.note };
}

export function ContentLink(props: { href: string; children: ReactNode }) {
  const context = useHelp();
  const link = resolveMarkdownLink(context, props.href);
  if (link === null) return <>{props.children}</>;
  const anchor = link.href.startsWith('/') ? (
    <AppLink href={link.href}>{props.children}</AppLink>
  ) : (
    <a href={link.href.startsWith('#') ? `#help-${link.href.slice(1)}` : link.href} {...(isExternal(link.href) ? { target: '_blank', rel: 'noopener noreferrer' } : {})}>
      {props.children}
    </a>
  );
  if (link.note === undefined) return anchor;
  return (
    <>
      {anchor} <span className="help-note">({link.note})</span>
    </>
  );
}
