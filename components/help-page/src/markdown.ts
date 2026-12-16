// A parser for the Markdown subset help pages use: headings, paragraphs, fenced code, lists, tables, quotes, rules,
// inline code, bold, emphasis and links. It builds a tree of plain data; nothing is ever treated as HTML, so tags in a
// page are shown as written. Text between `<!-- help:hide -->` and `<!-- help:end -->` is left out, as are comments.

export type Inline =
  | string
  | { readonly kind: 'code'; readonly text: string }
  | { readonly kind: 'strong' | 'em'; readonly children: readonly Inline[] }
  | { readonly kind: 'link'; readonly href: string; readonly children: readonly Inline[] };

export type Block =
  | { readonly kind: 'heading'; readonly level: number; readonly id: string; readonly children: readonly Inline[] }
  | { readonly kind: 'paragraph'; readonly children: readonly Inline[] }
  | { readonly kind: 'code'; readonly text: string }
  | { readonly kind: 'list'; readonly ordered: boolean; readonly start: number; readonly items: readonly (readonly Block[])[] }
  | { readonly kind: 'table'; readonly head: readonly (readonly Inline[])[]; readonly rows: readonly (readonly (readonly Inline[])[])[] }
  | { readonly kind: 'quote'; readonly children: readonly Block[] }
  | { readonly kind: 'rule' };

const FENCE = /^(\s*)(`{3,}|~{3,})/;
const HEADING = /^(#{1,6})\s+(.*?)\s*#*\s*$/;
const RULE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const QUOTE = /^\s{0,3}>\s?/;
const TABLE_SEPARATOR = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const ESCAPABLE = /[\\`*_{}[\]()<>#+\-.!|~]/;

// Left to right: a fenced block (kept as written, to its end or the end of the page), a hidden part, then a comment.
const SKIPPED = /(^[ \t]*(`{3,}|~{3,})[\s\S]*?(?:^[ \t]*\2.*$|(?![\s\S])))|<!--\s*help:hide\s*-->[\s\S]*?(?:<!--\s*help:end\s*-->|(?![\s\S]))|<!--[\s\S]*?-->/gm;

/** The page without hidden parts and comments. A part that is never ended hides the rest of the page. */
export const withoutHidden = (source: string): string =>
  source.replace(/\r\n?/g, '\n').replace(SKIPPED, (_, fenced: string | undefined) => fenced ?? '');

/** The index of the bracket closing the one at `open`, skipping code spans and escapes; -1 when there is none. */
function matching(text: string, open: number, left: string, right: string): number {
  let depth = 0;
  for (let i = open; i < text.length; i += 1) {
    const char = text.charAt(i);
    if (char === '\\') i += 1;
    else if (char === '`') {
      const end = text.indexOf('`', i + 1);
      if (end > 0) i = end;
    } else if (char === left) depth += 1;
    else if (char === right) {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  return -1;
}

export function parseInline(text: string): Inline[] {
  const out: Inline[] = [];
  let plain = '';
  const push = (node: Inline): void => {
    if (plain !== '') out.push(plain);
    plain = '';
    out.push(node);
  };
  for (let i = 0; i < text.length; i += 1) {
    const char = text.charAt(i);
    const rest = text.slice(i);
    if (char === '\\' && ESCAPABLE.test(text.charAt(i + 1))) {
      plain += text.charAt(i + 1);
      i += 1;
      continue;
    }
    if (char === '`') {
      const ticks = /^`+/.exec(rest)?.[0] ?? '`';
      const end = text.indexOf(ticks, i + ticks.length);
      if (end > 0) {
        push({ kind: 'code', text: text.slice(i + ticks.length, end).replace(/^ (.*) $/, '$1') });
        i = end + ticks.length - 1;
      } else {
        plain += ticks;
        i += ticks.length - 1;
      }
      continue;
    }
    const image = char === '!' && text.charAt(i + 1) === '[';
    if (char === '[' || image) {
      const open = image ? i + 1 : i;
      const close = matching(text, open, '[', ']');
      const end = close > 0 && text.charAt(close + 1) === '(' ? matching(text, close + 1, '(', ')') : -1;
      if (end > 0) {
        const href = text.slice(close + 2, end).trim().split(/\s+"/)[0] ?? '';
        const label = text.slice(open + 1, close);
        // Images are not loaded: their description is shown.
        if (image) plain += label;
        else push({ kind: 'link', href, children: parseInline(label) });
        i = end;
        continue;
      }
    }
    const auto = char === '<' ? /^<((?:https?:|mailto:)[^\s<>]+)>/.exec(rest) : null;
    if (auto?.[1] !== undefined) {
      push({ kind: 'link', href: auto[1], children: [auto[1]] });
      i += auto[0].length - 1;
      continue;
    }
    const strong = char === '*' ? /^\*\*(?=\S)([\s\S]*?\S)\*\*(?!\*)/.exec(rest) : null;
    const em = char === '*' && strong === null ? /^\*(?=[^\s*])([^*]*[^\s*])\*/.exec(rest) : null;
    const found = strong ?? em;
    if (found?.[1] !== undefined) {
      push({ kind: strong === null ? 'em' : 'strong', children: parseInline(found[1]) });
      i += found[0].length - 1;
      continue;
    }
    plain += char;
  }
  if (plain !== '') out.push(plain);
  return out;
}

export function plainText(nodes: readonly Inline[]): string {
  return nodes.map((node) => (typeof node === 'string' ? node : node.kind === 'code' ? node.text : plainText(node.children))).join('');
}

/** A heading's anchor, as GitHub writes it: lower case, punctuation dropped, spaces as hyphens. */
export function slugify(text: string): string {
  return text.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/\s/g, '-');
}

function cells(line: string): Inline[][] {
  // A pipe inside a code span or after a backslash does not end a cell.
  const parts: string[] = [''];
  let code = false;
  const body = line.trim().replace(/^\|/, '').replace(/(?<!\\)\|$/, '');
  for (let i = 0; i < body.length; i += 1) {
    const char = body.charAt(i);
    if (char === '`') code = !code;
    if (char === '\\' && body.charAt(i + 1) === '|') {
      parts[parts.length - 1] += '|';
      i += 1;
    } else if (char === '|' && !code) parts.push('');
    else parts[parts.length - 1] += char;
  }
  return parts.map((part) => parseInline(part.trim()));
}

const startsTable = (lines: readonly string[], i: number): boolean =>
  (lines[i] ?? '').includes('|') && (lines[i + 1] ?? '').includes('-') && TABLE_SEPARATOR.test(lines[i + 1] ?? '');

const startsBlock = (lines: readonly string[], i: number): boolean => {
  const line = lines[i] ?? '';
  return [FENCE, HEADING, RULE, QUOTE, ITEM].some((pattern) => pattern.test(line)) || startsTable(lines, i);
};

function parseBlocks(lines: readonly string[], ids: Map<string, number>): Block[] {
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i] ?? '';
    const fence = FENCE.exec(line);
    const heading = HEADING.exec(line);
    const item = ITEM.exec(line);
    if (line.trim() === '') {
      i += 1;
    } else if (fence !== null) {
      const [, indent = '', marker = ''] = fence;
      const body: string[] = [];
      for (i += 1; i < lines.length && !(lines[i] ?? '').trim().startsWith(marker); i += 1) {
        body.push((lines[i] ?? '').replace(new RegExp(`^\\s{0,${indent.length}}`), ''));
      }
      i += 1;
      blocks.push({ kind: 'code', text: body.join('\n') });
    } else if (heading !== null) {
      const children = parseInline(heading[2] ?? '');
      const slug = slugify(plainText(children));
      const seen = ids.get(slug) ?? 0;
      ids.set(slug, seen + 1);
      blocks.push({ kind: 'heading', level: heading[1]?.length ?? 1, id: seen === 0 ? slug : `${slug}-${seen}`, children });
      i += 1;
    } else if (RULE.test(line)) {
      blocks.push({ kind: 'rule' });
      i += 1;
    } else if (QUOTE.test(line)) {
      const body: string[] = [];
      for (; i < lines.length && QUOTE.test(lines[i] ?? ''); i += 1) body.push((lines[i] ?? '').replace(QUOTE, ''));
      blocks.push({ kind: 'quote', children: parseBlocks(body, ids) });
    } else if (startsTable(lines, i)) {
      const head = cells(line);
      const rows: Inline[][][] = [];
      for (i += 2; i < lines.length && (lines[i] ?? '').includes('|'); i += 1) rows.push(cells(lines[i] ?? ''));
      blocks.push({ kind: 'table', head, rows });
    } else if (item !== null) {
      const indent = item[1]?.length ?? 0;
      const ordered = /\d/.test(item[2] ?? '');
      const items: string[][] = [];
      while (i < lines.length) {
        const current = lines[i] ?? '';
        const next = ITEM.exec(current);
        const depth = current.length - current.trimStart().length;
        if (next !== null && (next[1]?.length ?? 0) <= indent) {
          if (/\d/.test(next[2] ?? '') !== ordered) break;
          items.push([next[3] ?? '']);
        } else if (current.trim() === '') {
          const after = lines.slice(i + 1).find((l) => l.trim() !== '') ?? '';
          if (!ITEM.test(after) && after.length - after.trimStart().length <= indent) break;
          items.at(-1)?.push('');
        } else if (depth > indent) items.at(-1)?.push(current.slice(Math.min(depth, indent + 2)));
        else if (!startsBlock(lines, i)) items.at(-1)?.push(current.trim());
        else break;
        i += 1;
      }
      blocks.push({
        kind: 'list',
        ordered,
        start: ordered ? Number.parseInt(item[2] ?? '1', 10) : 1,
        items: items.map((body) => parseBlocks(body, ids)),
      });
    } else {
      const body = [line.trim()];
      for (i += 1; i < lines.length && (lines[i] ?? '').trim() !== '' && !startsBlock(lines, i); i += 1) {
        body.push((lines[i] ?? '').trim());
      }
      blocks.push({ kind: 'paragraph', children: parseInline(body.join(' ')) });
    }
  }
  return blocks;
}

export const parseMarkdown = (source: string): Block[] => parseBlocks(withoutHidden(source).split('\n'), new Map());
