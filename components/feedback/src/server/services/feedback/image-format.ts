import type { FeedbackImageFormat } from '../../ports/feedback/index.ts';

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const JPEG_SIGNATURE = [0xff, 0xd8, 0xff];
const RIFF_SIGNATURE = [0x52, 0x49, 0x46, 0x46]; // "RIFF"
const WEBP_SIGNATURE = [0x57, 0x45, 0x42, 0x50]; // "WEBP", after the four size bytes
const WEBP_OFFSET = 8;

export const IMAGE_EXTENSIONS: Readonly<Record<FeedbackImageFormat, string>> = { png: 'png', jpeg: 'jpg', webp: 'webp' };

const matches = (bytes: Uint8Array, signature: readonly number[], offset = 0): boolean =>
  signature.every((byte, i) => bytes[offset + i] === byte);

/** The format the leading bytes declare, or null for anything else. Nothing the sender says is trusted. */
export function detectImageFormat(bytes: Uint8Array): FeedbackImageFormat | null {
  if (matches(bytes, PNG_SIGNATURE)) return 'png';
  if (matches(bytes, JPEG_SIGNATURE)) return 'jpeg';
  if (matches(bytes, RIFF_SIGNATURE) && matches(bytes, WEBP_SIGNATURE, WEBP_OFFSET)) return 'webp';
  return null;
}
