// Every image is downscaled and re-encoded in the browser before it is shown or sent. That also drops metadata such as
// a photo's location.
import { FEEDBACK_IMAGE_TYPES, FEEDBACK_LIMITS } from './contract.ts';

export const FEEDBACK_IMAGE_MAX_EDGE = 1600;
/** A larger source file is refused before it is decoded. */
export const FEEDBACK_SOURCE_MAX_BYTES = 26_214_400;
const QUALITIES = [0.85, 0.7, 0.5];
const SHRINK = 0.75;
const SIZE_STEPS = 6;
const BACKGROUND = 'white'; // behind transparency, which JPEG cannot keep

/** The decoded size of a base64 data URL, in bytes. */
export function dataUrlBytes(url: string): number {
  const data = url.slice(url.indexOf(',') + 1);
  const padding = data.endsWith('==') ? 2 : data.endsWith('=') ? 1 : 0;
  return (data.length / 4) * 3 - padding;
}

/** WebP where the browser can write it, else JPEG; smaller and rougher until it fits. Null when it cannot. */
export function encodeImage(source: CanvasImageSource, width: number, height: number): string | null {
  if (width <= 0 || height <= 0) return null;
  let scale = Math.min(1, FEEDBACK_IMAGE_MAX_EDGE / Math.max(width, height));
  for (let step = 0; step < SIZE_STEPS; step += 1, scale *= SHRINK) {
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    const context = canvas.getContext('2d');
    if (context === null) return null;
    context.fillStyle = BACKGROUND;
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.drawImage(source, 0, 0, canvas.width, canvas.height);
    for (const quality of QUALITIES) {
      let url = canvas.toDataURL('image/webp', quality);
      if (!url.startsWith('data:image/webp')) url = canvas.toDataURL('image/jpeg', quality);
      if (!url.startsWith('data:image/')) return null;
      if (dataUrlBytes(url) <= FEEDBACK_LIMITS.imageMaxBytes) return url;
    }
  }
  return null;
}

/** A pasted or picked file as a data URL ready to send, or null when it is not a usable PNG, JPEG or WebP image. */
export async function prepareImage(file: Blob): Promise<string | null> {
  if (!FEEDBACK_IMAGE_TYPES.some((type) => type === file.type) || file.size > FEEDBACK_SOURCE_MAX_BYTES) return null;
  try {
    const bitmap = await createImageBitmap(file);
    try {
      return encodeImage(bitmap, bitmap.width, bitmap.height);
    } finally {
      bitmap.close();
    }
  } catch {
    return null;
  }
}
