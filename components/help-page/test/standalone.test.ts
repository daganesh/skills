// The component must stay copyable: it imports only itself and React, styles only through its own tokens, and never
// writes HTML or reaches the network by itself.
import * as fs from 'node:fs';
import * as path from 'node:path';
import { describe, expect, it } from 'vitest';

const ROOT = path.resolve(import.meta.dirname, '..');
const read = (file: string): string => fs.readFileSync(path.join(ROOT, file), 'utf8');
const sources = fs.readdirSync(path.join(ROOT, 'src')).filter((file) => /\.tsx?$/.test(file));
const imports = (file: string): string[] =>
  [...read(`src/${file}`).matchAll(/(?:\bfrom\s+|\bimport\s*\(\s*|^\s*import\s+)['"]([^'"]+)['"]/gm)].map((m) => m[1] ?? '');
const allowed = (specifier: string): boolean =>
  specifier === 'react' || (specifier.startsWith('./') && fs.existsSync(path.join(ROOT, 'src', specifier)));

describe('the component stands alone', () => {
  it('ST1 imports only its own files and React', () => {
    expect(sources.length).toBeGreaterThan(5);
    expect(sources.flatMap((file) => imports(file).filter((specifier) => !allowed(specifier)).map((s) => `${file}: ${s}`))).toEqual([]);
    expect([allowed('../app/x.ts'), allowed('express')]).toEqual([false, false]);
  });

  it('ST2 never writes HTML, runs text, styles inline, or reaches the network by itself', () => {
    const banned = /dangerouslySetInnerHTML|innerHTML|outerHTML|insertAdjacentHTML|DOMParser|document\.write|\beval\(|new Function|\bfetch\(|XMLHttpRequest|sendBeacon|WebSocket|localStorage|style=\{/;
    expect(sources.filter((file) => banned.test(read(`src/${file}`)))).toEqual([]);
  });

  it('ST3 the styles use only their own tokens, all defined in the sample, and import nothing', () => {
    const css = read('src/help.css').replace(/\/\*[\s\S]*?\*\//g, '');
    expect(css).not.toMatch(/@import|url\(/);
    const used = [...css.matchAll(/var\((--[\w-]+)/g)].map((m) => m[1] ?? '');
    expect(used.length).toBeGreaterThan(0);
    expect(used.filter((name) => !name.startsWith('--help-') || !read('sample/tokens.css').includes(`${name}:`))).toEqual([]);
  });
});
