// A picture of what is on screen, drawn from the page itself (html-to-image: no screen-sharing prompt). It works under
// a strict Content Security Policy that allows `img-src data:`; it needs no inline script or style.
import { encodeImage } from './images.ts';

/** Never drawn: anything marked `data-feedback-redact`, and password, one-time code and payment card fields. */
export const FEEDBACK_REDACT_SELECTOR =
  '[data-feedback-redact], input[type="password"], input[autocomplete="one-time-code"], input[autocomplete^="cc-"], ' +
  'input[autocomplete="current-password"], input[autocomplete="new-password"]';

export const CAPTURE_TIMEOUT_MS = 10_000;
const MAX_PIXEL_RATIO = 2;
const MAX_VIEW_EDGE = 1600;
const MAX_CANVAS_EDGE = 16_000; // browsers cannot make larger canvases
const TRANSPARENT = /^transparent$|,\s*0\)$/;

export interface CaptureOptions {
  /** Extra elements to leave out, besides `FEEDBACK_REDACT_SELECTOR`. */
  readonly redactSelector?: string | undefined;
}

interface Pinned {
  readonly element: HTMLElement;
  readonly fixed: boolean;
  readonly layer: number; // its z-index
}

/**
 * The elements that do not scroll with the page, lowest first: every fixed one (even inside another, as it can sit
 * anywhere on screen) and, once scrolled, the outermost sticky ones.
 */
function pinnedElements(scrolled: boolean, hidden: (element: Element) => boolean): Pinned[] {
  const found: Pinned[] = [];
  for (const element of document.body.querySelectorAll<HTMLElement>('*')) {
    const { position, zIndex } = getComputedStyle(element);
    const fixed = position === 'fixed';
    const stuck = scrolled && position === 'sticky' && !found.some((outer) => outer.element.contains(element));
    if ((fixed || stuck) && !hidden(element)) found.push({ element, fixed, layer: Number(zIndex) || 0 });
  }
  return found.sort((a, b) => a.layer - b.layer);
}

function backgroundColor(): string {
  for (const element of [document.body, document.documentElement]) {
    const color = getComputedStyle(element).backgroundColor;
    if (color !== '' && !TRANSPARENT.test(color)) return color;
  }
  return 'white';
}

async function drawViewport(options: CaptureOptions): Promise<string | null> {
  const { toCanvas } = await import('html-to-image');
  const selector = [FEEDBACK_REDACT_SELECTOR, options.redactSelector].filter(Boolean).join(', ');
  const body = document.body;
  const view = { width: document.documentElement.clientWidth, height: window.innerHeight };
  const bounds = body.getBoundingClientRect();
  const page = { width: bounds.width, height: Math.max(body.scrollHeight, view.height) };
  const ratio = Math.min(
    window.devicePixelRatio || 1,
    MAX_PIXEL_RATIO,
    MAX_VIEW_EDGE / Math.max(view.width, view.height, 1),
    MAX_CANVAS_EDGE / Math.max(page.width, page.height, 1),
  );
  const background = backgroundColor();
  const redacted = (element: Element): boolean => element.closest(selector) !== null;
  const pinned = pinnedElements(bounds.top < 0, redacted);
  const fixed = new Set<Node>(pinned.filter((item) => item.fixed).map((item) => item.element));
  const keep = (node: Node): boolean => !(node instanceof Element && node.matches(selector));
  const settings = { skipFonts: true, pixelRatio: ratio };

  // The whole page first, then the part in view; pinned bars are drawn on top, where the user sees them.
  const inFlow = (node: Node): boolean => keep(node) && !fixed.has(node);
  const full = await toCanvas(body, { ...settings, ...page, backgroundColor: background, filter: inFlow });
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(view.width * ratio);
  canvas.height = Math.round(view.height * ratio);
  const context = canvas.getContext('2d');
  if (context === null) return null;
  context.fillStyle = background;
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(full, bounds.left * ratio, bounds.top * ratio);
  for (const { element } of pinned) {
    const box = element.getBoundingClientRect();
    if (box.width < 1 || box.height < 1 || box.bottom <= 0 || box.top >= view.height) continue;
    if (box.right <= 0 || box.left >= view.width) continue;
    const layer = await toCanvas(element, {
      ...settings,
      width: box.width,
      height: box.height,
      filter: inFlow, // a fixed element inside this one has its own layer
      style: { position: 'relative', top: '0', left: '0', right: 'auto', bottom: 'auto', margin: '0', transform: 'none' },
    });
    context.drawImage(layer, box.left * ratio, box.top * ratio);
  }
  return encodeImage(canvas, canvas.width, canvas.height);
}

/** The screen as a data URL, or null when it cannot be drawn in time: the report is then sent without it. */
export async function captureScreenshot(options: CaptureOptions = {}): Promise<string | null> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const tooSlow = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), CAPTURE_TIMEOUT_MS);
  });
  try {
    return await Promise.race([drawViewport(options), tooSlow]);
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}
