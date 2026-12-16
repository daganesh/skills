// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CAPTURE_TIMEOUT_MS, captureScreenshot } from '../../src/web/feedback/capture.ts';
import { dataUrlBytes, encodeImage, prepareImage } from '../../src/web/feedback/images.ts';

const toCanvas = vi.hoisted(() => vi.fn());
vi.mock('html-to-image', () => ({ toCanvas }));

interface Rendered {
  readonly node: Element;
  readonly filter: (node: Node) => boolean;
}

const drawn: { width: number; height: number }[] = [];
let encode: (canvas: HTMLCanvasElement, type: string, quality: number) => string;
const dataUrl = (type: string, bytes: number): string => `data:${type};base64,${'A'.repeat(Math.ceil(bytes / 3) * 4)}`;

beforeEach(() => {
  encode = (_canvas, type) => dataUrl(type, 30);
  drawn.length = 0;
  toCanvas.mockReset();
  toCanvas.mockImplementation(async () => document.createElement('canvas'));
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(
    () => ({ fillRect: () => undefined, drawImage: () => undefined }) as unknown as CanvasRenderingContext2D,
  );
  vi.spyOn(HTMLCanvasElement.prototype, 'toDataURL').mockImplementation(function (this: HTMLCanvasElement, type, quality) {
    drawn.push({ width: this.width, height: this.height });
    return encode(this, type ?? 'image/png', quality as number);
  });
});
afterEach(() => {
  document.body.innerHTML = '';
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const renders = (): Rendered[] =>
  toCanvas.mock.calls.map(([node, options]) => ({ node: node as Element, filter: (options as Rendered).filter }));
const byId = (id: string): Element => document.getElementById(id) as Element;

describe('screenshot', () => {
  it('SC1 leaves out passwords, codes, card fields and everything marked as secret', async () => {
    document.body.innerHTML = `
      <p id="text">visible</p>
      <input id="plain" type="text">
      <input id="password" type="password">
      <input id="code" autocomplete="one-time-code">
      <input id="card" autocomplete="cc-number">
      <input id="shown-password" type="text" autocomplete="current-password">
      <div id="marked" data-feedback-redact=""><input type="text"></div>
      <div id="custom" class="api-key">k</div>`;
    await captureScreenshot({ redactSelector: '.api-key' });
    const [page] = renders();
    expect(page?.node).toBe(document.body);
    const kept = [...document.body.children].filter((element) => page?.filter(element)).map((element) => element.id);
    expect(kept).toEqual(['text', 'plain']);
    expect(page?.filter(byId('text').firstChild as Node)).toBe(true); // text nodes
  });

  it('SC2 draws fixed bars separately, where they are on screen, and never a secret one', async () => {
    document.body.innerHTML = `
      <nav id="bar" style="position: fixed"><span>inner</span></nav>
      <div id="secret" data-feedback-redact="" style="position: fixed">secret</div>
      <p id="text">visible</p>`;
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(
      () => ({ top: 0, left: 0, bottom: 40, right: 300, width: 300, height: 40 }) as DOMRect,
    );
    vi.spyOn(document.documentElement, 'clientWidth', 'get').mockReturnValue(360);
    await expect(captureScreenshot()).resolves.toMatch(/^data:image\/webp/);
    const [page, bar, ...more] = renders();
    expect(page?.filter(byId('bar'))).toBe(false);
    expect(page?.filter(byId('text'))).toBe(true);
    expect(bar?.node).toBe(byId('bar'));
    expect(more).toEqual([]); // not the secret bar
  });

  it('SC2b once scrolled, draws a sticky header and, on its own layer, a fixed bar inside it', async () => {
    document.body.innerHTML = `
      <div id="toggle" style="position: fixed; z-index: 20">toggle</div>
      <header id="header" style="position: sticky; z-index: 10">
        <nav id="bar" style="position: fixed; z-index: 15"><b style="position: sticky">inner</b></nav>
        <i style="position: sticky">nested</i>
      </header>`;
    vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
      const top = this === document.body ? -500 : 0;
      return { top, left: 0, bottom: top + 40, right: 300, width: 300, height: 40 } as DOMRect;
    });
    vi.spyOn(document.documentElement, 'clientWidth', 'get').mockReturnValue(360);
    await captureScreenshot();
    const [page, header, bar, toggle, ...more] = renders();
    expect([header?.node, bar?.node, toggle?.node]).toEqual([byId('header'), byId('bar'), byId('toggle')]);
    expect(more).toEqual([]);
    expect(page?.filter(byId('bar'))).toBe(false);
    expect(header?.filter(byId('bar'))).toBe(false);
  });

  it('SC3 answers null when the page cannot be drawn', async () => {
    toCanvas.mockRejectedValue(new Error('refused'));
    await expect(captureScreenshot()).resolves.toBeNull();
  });

  it('SC4 gives up on a drawing that takes too long', async () => {
    vi.useFakeTimers();
    toCanvas.mockImplementation(() => new Promise(() => undefined));
    const result = captureScreenshot();
    await vi.advanceTimersByTimeAsync(CAPTURE_TIMEOUT_MS);
    await expect(result).resolves.toBeNull();
  });
});

describe('image preparation', () => {
  const source = {} as CanvasImageSource;
  const MiB = 1_048_576;

  it('IM1 measures a data URL', () => {
    expect(dataUrlBytes('data:image/png;base64,AAAA')).toBe(3);
    expect(dataUrlBytes('data:image/png;base64,AAA=')).toBe(2);
    expect(dataUrlBytes('data:image/png;base64,AA==')).toBe(1);
  });

  it('IM2 downscales to 1600 pixels on the longer side, and never enlarges', () => {
    encodeImage(source, 4000, 3000);
    encodeImage(source, 800, 600);
    expect(drawn).toEqual([{ width: 1600, height: 1200 }, { width: 800, height: 600 }]);
  });

  it('IM3 writes JPEG where the browser cannot write WebP', () => {
    encode = (_canvas, type) => dataUrl(type === 'image/webp' ? 'image/png' : type, 30);
    expect(encodeImage(source, 10, 10)).toMatch(/^data:image\/jpeg/);
  });

  it('IM4 lowers the quality, then the size, until the image fits the server limit', () => {
    encode = (canvas, type) => dataUrl(type, canvas.width * canvas.height * 2);
    const url = encodeImage(source, 1600, 1600) as string;
    expect(dataUrlBytes(url)).toBeLessThanOrEqual(MiB);
    expect(drawn.at(-1)?.width).toBeLessThan(1600);
    encode = (_canvas, type) => dataUrl(type, 2 * MiB);
    expect(encodeImage(source, 1600, 1600)).toBeNull();
  });

  it('IM5 re-encodes an accepted file, and refuses other types, huge files and unreadable ones', async () => {
    const close = vi.fn();
    const decode = vi.fn(async () => ({ width: 20, height: 10, close }));
    vi.stubGlobal('createImageBitmap', decode);
    await expect(prepareImage(new Blob(['x'], { type: 'image/png' }))).resolves.toMatch(/^data:image\/webp/);
    expect(close).toHaveBeenCalledTimes(1);
    await expect(prepareImage(new Blob(['x'], { type: 'image/svg+xml' }))).resolves.toBeNull();
    await expect(prepareImage({ type: 'image/png', size: 30 * MiB } as Blob)).resolves.toBeNull();
    expect(decode).toHaveBeenCalledTimes(1);
    decode.mockRejectedValueOnce(new Error('broken'));
    await expect(prepareImage(new Blob(['x'], { type: 'image/jpeg' }))).resolves.toBeNull();
  });
});
