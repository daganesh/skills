// A standalone help centre: a navigation tree, Markdown guides, and an API reference with examples and a read-only
// explorer generated from an OpenAPI document. It needs React and `help.css`, and imports nothing else.
export { HelpCentre } from './HelpCentre.tsx';
export type { HelpCentreProps } from './HelpCentre.tsx';
export { buildRequest, explorableOperation } from './explorer.ts';
export type { ExplorerRequest } from './explorer.ts';
export { safeHref } from './links.ts';
export { parseMarkdown, slugify, withoutHidden } from './markdown.ts';
export type { HelpStrings } from './strings.ts';
export type {
  ApiDocument,
  ApiOperation,
  HelpConfig,
  HelpExplorer,
  HelpLink,
  HelpNavNode,
  HelpRequest,
  HelpResponse,
  JsonSchema,
} from './types.ts';
