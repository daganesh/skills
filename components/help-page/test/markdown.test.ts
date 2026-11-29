import { describe, expect, it } from 'vitest';
import { parseMarkdown, safeHref, slugify, withoutHidden } from '../src/index.ts';

describe('markdown subset', () => {
  it('MD1 headings with anchors as GitHub writes them; repeats are numbered', () => {
    expect(parseMarkdown('## Limits and errors\n## Limits and errors\n### `a b`, c!')).toEqual([
      { kind: 'heading', level: 2, id: 'limits-and-errors', children: ['Limits and errors'] },
      { kind: 'heading', level: 2, id: 'limits-and-errors-1', children: ['Limits and errors'] },
      { kind: 'heading', level: 3, id: 'a-b-c', children: [{ kind: 'code', text: 'a b' }, ', c!'] },
    ]);
    expect(slugify('1. Connect')).toBe('1-connect');
  });

  it('MD2 paragraphs, inline code, bold, emphasis, links and addresses in angle brackets', () => {
    expect(parseMarkdown('One **two *three*** and `x | <b>`\nnext [a [b]](help:c "title") <https://example.com>')).toEqual([
      {
        kind: 'paragraph',
        children: [
          'One ',
          { kind: 'strong', children: ['two ', { kind: 'em', children: ['three'] }] },
          ' and ',
          { kind: 'code', text: 'x | <b>' },
          ' next ',
          { kind: 'link', href: 'help:c', children: ['a [b]'] },
          ' ',
          { kind: 'link', href: 'https://example.com', children: ['https://example.com'] },
        ],
      },
    ]);
    expect(parseMarkdown('snake_case_name 2 * 3 * 4 \\*not\\* `open')).toEqual([
      { kind: 'paragraph', children: ['snake_case_name 2 * 3 * 4 *not* `open'] },
    ]);
    expect(parseMarkdown('![A drawing](https://example.com/x.png)')).toEqual([{ kind: 'paragraph', children: ['A drawing'] }]);
  });

  it('MD3 fenced code is kept as written, also inside a list', () => {
    expect(parseMarkdown('```json\n{ "a": "<x>" }\n<!-- kept -->\n```')).toEqual([{ kind: 'code', text: '{ "a": "<x>" }\n<!-- kept -->' }]);
    expect(parseMarkdown('1. Step\n\n   ```\n   run\n   ```\n2. Next')).toEqual([
      {
        kind: 'list',
        ordered: true,
        start: 1,
        items: [
          [{ kind: 'paragraph', children: ['Step'] }, { kind: 'code', text: 'run' }],
          [{ kind: 'paragraph', children: ['Next'] }],
        ],
      },
    ]);
    expect(parseMarkdown('```\nnever closed')).toEqual([{ kind: 'code', text: 'never closed' }]);
  });

  it('MD4 lists, nested lists, tables, quotes and rules', () => {
    const [list, table, quote, rule] = parseMarkdown('- a\n  - b\n- c\n\n| H | `a|b` |\n|---|:--|\n| x \\| y | z |\n\n> quoted\n\n---');
    expect(list).toMatchObject({ kind: 'list', ordered: false });
    expect(list?.kind === 'list' ? list.items.map((item) => item.map((block) => block.kind)) : []).toEqual([['paragraph', 'list'], ['paragraph']]);
    expect(table).toEqual({ kind: 'table', head: [['H'], [{ kind: 'code', text: 'a|b' }]], rows: [[['x | y'], ['z']]] });
    expect(quote).toEqual({ kind: 'quote', children: [{ kind: 'paragraph', children: ['quoted'] }] });
    expect(rule).toEqual({ kind: 'rule' });
  });

  it('MD5 comments and hidden parts are left out; an unended hidden part hides the rest', () => {
    expect(withoutHidden('a<!-- x -->b <!-- help:hide -->secret<!-- help:end --> c')).toBe('ab  c');
    expect(withoutHidden('a\n<!-- help:hide -->\n## Secret\n```\nx\n```\n<!-- help:end -->\nb')).toBe('a\n\nb');
    expect(withoutHidden('a\r\n<!-- help:hide -->\nsecret')).toBe('a\n');
  });

  it('MD6 odd input ends and yields text', () => {
    for (const source of ['[', '](', '**', '`'.repeat(50), '|', '> ', '- ', '#', '[a](', '<'.repeat(2000), '*a'.repeat(500)]) {
      expect(() => parseMarkdown(source), source.slice(0, 10)).not.toThrow();
    }
  });
});

describe('link safety', () => {
  it('LS1 allows web, mail, anchors and paths of this site', () => {
    for (const href of ['https://example.com/a?b=1', 'HTTP://example.com', 'mailto:a@example.com', '/help/x', '#x']) {
      expect(safeHref(href), href).toBe(href);
    }
  });

  it('LS2 refuses every other scheme, other sites without a scheme, and disguised addresses', () => {
    const refused = [
      '', 'javascript:alert(1)', 'JavaScript:alert(1)', 'data:text/html,x', 'vbscript:x', 'file:///etc/passwd', 'blob:x',
      'app:products', '//example.com', '/\\example.com', '\\\\example.com', ' https://example.com', 'java\tscript:x',
      'java\u0000script:x', 'https://exa​mple.com', 'relative/page', '../up',
    ];
    for (const href of refused) expect(safeHref(href), JSON.stringify(href)).toBeNull();
  });
});
