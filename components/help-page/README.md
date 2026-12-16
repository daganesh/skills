# help-page

A help centre for a web app, as one folder of React components:

- a navigation tree that drills down to pages, each with its own address;
- Markdown guides, rendered by a small built-in renderer (no raw HTML);
- an API reference generated from your OpenAPI 3 document: parameter and field tables, rules, example requests and payloads;
- an optional live explorer that sends **read-only** requests, only for operations you list;
- three columns on wide screens (the third only when it has content), two on medium ones, one on a phone.

To have an agent write the pages and wire it up, use the [`create-help-centre`](../../plugins/develop/skills/create-help-centre/README.md) skill.

It imports React and nothing else. It makes no network request of its own, writes no HTML and sets no inline styles, so it works under a strict Content Security Policy.

## Files

| Path | Holds |
|---|---|
| `src/` | The component. Copy this folder |
| `src/types.ts` | The whole interface: `HelpConfig`, `HelpNavNode`, `ApiDocument` |
| `src/help.css` | All styling, written against `--help-*` tokens only |
| `src/strings.en.ts` | English texts to start from |
| `sample/` | Generic sample content, example tokens and an example host |
| `test/` | Tests of the component |

## Try it and test it

```sh
npm install
npm run typecheck
npm test
npx vite sample        # open the printed address, then add /help
```

## Add it to an app

Requirements: React 19 (tested with 19.3.1), TypeScript that allows `.ts` / `.tsx` import suffixes (`allowImportingTsExtensions`) and the automatic JSX runtime, and a bundler that handles them (tested with Vite 8).

1. Copy `src/` into your app, for example as `src/help/`. Change nothing inside it; everything app-specific is passed in.
2. Import `help.css` once, and define every `--help-*` token it uses (copy `sample/tokens.css` and map the values to your design tokens). Set `--help-sticky-top` to the height of any fixed header.
3. Give it the width it needs: the third column appears from `70rem` of window width.
4. Route every address under your base path (`/help` and `/help/...`) to one component, and make your server answer them with the app (single-page fallback).
5. Render it (see `sample/ExampleHost.tsx`):

```tsx
<HelpCentre config={config} path={pathAfterBase} hash={window.location.hash} focusTitle={arrivedByInAppNavigation} />
```

6. Run the checks under "Check your integration" below.

### Configuration

| Field | Meaning |
|---|---|
| `basePath` | Where it is mounted, without a trailing slash |
| `nav` | The tree. A node is `{ slug, title, summary? }` plus one of `children` (a section), `markdown: () => Promise<string>` with optional `operations` (a page), or `api: true` (the generated reference) |
| `loadDocument` | `() => Promise<ApiDocument>` |
| `strings` | Every text around your content (`HelpStrings`) |
| `navigate(href)` | In-app navigation for paths starting with `/` |
| `resolveLink(href)` | Optional. Return `{ href, note? }`, `null` (show plain text) or `undefined` (default) |
| `publicUrl` | Prefix of example requests, for example `https://example.com` |
| `explorer` | Optional `{ allow, send, initialValues? }`; without it nothing can be run |

Keep `nav`, `loadDocument` and each `markdown` function stable between renders (define them outside the component or memoise them): a new identity loads again.

### Pages

Supported Markdown: headings, paragraphs, fenced code, inline code, bold, `*emphasis*`, links, `<https://...>`, ordered, unordered and nested lists, tables, quotes and rules. Images show their description; HTML is shown as text; underscores are not emphasis. A level-1 title at the top of a page is replaced by the navigation title.

- `help:<path>` links to a help page, `#heading-name` to a heading (anchors are made as GitHub makes them).
- Other links go to `resolveLink`; by default only `http`, `https` and `mailto` become links.
- Text between `<!-- help:hide -->` and `<!-- help:end -->` is left out, so a repository document can also be a help page. All other comments are removed too, also ones written in inline code.

Load pages and the OpenAPI document as files from your own site rather than bundling them, if size matters. Whatever you load as a static file is public, even if the help route needs sign-in: put nothing private in it, or serve it from an authenticated endpoint.

### The API document

Any OpenAPI 3 document with JSON bodies. Local references (`#/components/schemas/...`, `#/components/responses/...`) are followed. Operations are grouped by their first tag. The base of paths is `servers[0].url`; for the explorer it must be a path on your own site such as `/api`.

Optional extensions, best generated from the code that enforces them, with a test that fails when they drift:

| Extension | On | Shape |
|---|---|---|
| `x-auth` | operation | a key of `strings.auth`; default `public` when `security` is empty, else `session` |
| `x-agent` | operation | `{ access: 'read' \| 'write', scope?, omit?: string[] }`: what an agent token may call; `scope` is a key of `strings.scopes`; `omit` lists body fields agents cannot send. Examples then use `Authorization: Bearer $TOKEN` |
| `x-mcp-tool` | operation | `{ name, title?, description?, inputSchema? }`: listed on the generated "MCP tools" page |

An operation that is neither public nor has `x-agent` shows only its request line.

## The explorer and safety

The component runs a request only if **all** of these hold: the operation id is in `explorer.allow`; exactly one operation has that id; its method is `GET`; it has no request body and only path and query parameters; every value fits the parameter's schema and is not `.` or `..`; and the result is a path on your own site. Values are encoded. The answer is shown as text, cut at 20,000 characters.

What it cannot know is whether a `GET` is harmless. **That is your job**: list only operations that write nothing (including "last seen" marks), start nothing, send nothing, export nothing and have no tight limit or cost. Test it on your server: call each listed operation and assert that nothing was written.

Your `send` function should fix the method to `GET`, set `redirect: 'error'`, and handle an expired session.

## Content Security Policy

Nothing here needs more than `default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'`. Check that your bundler does not turn small content files into `data:` addresses, which `connect-src 'self'` refuses (in Vite, `build.assetsInlineLimit`).

## Accessibility and layout

The tree is a `nav` of nested lists with separate links and open/close buttons (`aria-expanded`), the current page marked `aria-current="page"`; on narrow screens it sits behind a button, closes on Escape and when a page is chosen. A new page focuses its title. Controls are `--help-tap` high; links inside sentences are inline. Code and tables scroll inside their own boxes. Styles use logical properties. The third column uses the CSS `:has()` selector.

## Check your integration

- Every page of your tree loads, and every `help:`, anchor and resolved link leads somewhere.
- The reference marks match your server's rules.
- The explorer can run exactly your list, and your server test shows those requests change nothing.
- No Content Security Policy violation in a real browser, and no sideways scrolling at 360 px, in light and dark.

## Limits

One language at a time. No search. No syntax highlighting. Request examples are `curl` only. Examples are made from schemas (required properties, or the first one when none is required), so check that they make sense for your API; one variant is shown per top-level `oneOf`. The explorer cannot send header or cookie parameters. Browser testing was done in Chromium only.

## Licence

MIT, see [LICENSE](LICENSE).
