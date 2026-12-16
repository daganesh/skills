// The navigation config and the OpenAPI document as one tree of pages, each with its own path.
import { listOperations, titleOf } from './openapi.ts';
import type { OperationEntry } from './openapi.ts';
import type { ApiDocument, HelpNavNode } from './types.ts';

export type PageNode = {
  readonly path: string; // below the base path, without slashes at the ends
  readonly title: string;
  readonly summary?: string | undefined;
  readonly children: readonly PageNode[];
} & (
  | { readonly kind: 'section' }
  | { readonly kind: 'markdown'; readonly load: () => Promise<string>; readonly operations: readonly string[] }
  | { readonly kind: 'api' }
  | { readonly kind: 'tools' }
  | { readonly kind: 'group'; readonly operations: readonly OperationEntry[] }
  | { readonly kind: 'operation'; readonly entry: OperationEntry }
);

export const TOOLS_SLUG = 'mcp-tools';
const join = (parent: string, slug: string): string => (parent === '' ? slug : `${parent}/${slug}`);
const urlSlug = (text: string): string => text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'other';

function apiChildren(doc: ApiDocument, base: string, toolsTitle: string): PageNode[] {
  const entries = listOperations(doc);
  const tags = [...new Set([...(doc.tags ?? []).map((tag) => tag.name), ...entries.map((entry) => entry.tag)])];
  const groups = tags.flatMap((tag): PageNode[] => {
    const operations = entries.filter((entry) => entry.tag === tag);
    if (operations.length === 0) return [];
    const path = join(base, urlSlug(tag));
    const children = operations.map(
      (entry): PageNode => ({ kind: 'operation', path: join(path, entry.id), title: titleOf(entry), entry, children: [] }),
    );
    return [{ kind: 'group', path, title: tag, operations, children }];
  });
  if (!entries.some((entry) => entry.operation['x-mcp-tool'] !== undefined)) return groups;
  return [...groups, { kind: 'tools', path: join(base, TOOLS_SLUG), title: toolsTitle, children: [] }];
}

export function buildTree(nav: readonly HelpNavNode[], doc: ApiDocument | null, toolsTitle: string, parent = ''): PageNode[] {
  return nav.map((node): PageNode => {
    const common = { path: join(parent, node.slug), title: node.title, summary: node.summary };
    if ('children' in node) {
      return { ...common, kind: 'section', children: buildTree(node.children, doc, toolsTitle, common.path) };
    }
    if ('markdown' in node) {
      return { ...common, kind: 'markdown', load: node.markdown, operations: node.operations ?? [], children: [] };
    }
    return { ...common, kind: 'api', children: doc === null ? [] : apiChildren(doc, common.path, toolsTitle) };
  });
}

export function findPage(tree: readonly PageNode[], path: string): PageNode | null {
  for (const node of tree) {
    if (node.path === path) return node;
    if (path.startsWith(`${node.path}/`)) return findPage(node.children, path);
  }
  return null;
}

/** True when `path` is inside the API reference, whose pages exist only once the document is there. */
export const inApi = (nav: readonly PageNode[], path: string): boolean =>
  nav.some((node) => (node.kind === 'api' ? path.startsWith(`${node.path}/`) : inApi(node.children, path)));
