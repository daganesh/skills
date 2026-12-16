// Fixtures of the feedback component's own tests: they import nothing from the host app.
import type { FeedbackImage, FeedbackReport } from '../../src/server/services/feedback/index.ts';

const withHeader = (header: number[], length = 64): Buffer =>
  Buffer.concat([Buffer.from(header), Buffer.alloc(Math.max(0, length - header.length), 7)]);

export const PNG = withHeader([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
export const JPEG = withHeader([0xff, 0xd8, 0xff, 0xe0]);
export const WEBP = withHeader([0x52, 0x49, 0x46, 0x46, 1, 0, 0, 0, 0x57, 0x45, 0x42, 0x50]);
export const GIF = Buffer.from('GIF89a-not-accepted-here--');
export const SVG = Buffer.from('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>');
export const pngOfSize = (length: number): Buffer => withHeader([...PNG.subarray(0, 8)], length);

export const SUBMISSION_ID = '0f8fad5b-d9cb-469f-a165-70867728950e';
export const OTHER_ID = '7c9e6679-7425-40de-944b-e07fc1f90ae7';

export const image = (bytes: Buffer): { data: string } => ({ data: bytes.toString('base64') });

export const requestBody = (extra: Record<string, unknown> = {}): Record<string, unknown> => ({
  id: SUBMISSION_ID,
  type: 'bug',
  severity: 'warning',
  title: 'Save button does nothing',
  description: 'Press save. Nothing happens.',
  ...extra,
});

export const stored = (kind: FeedbackImage['kind'], fileName: string, bytes: Buffer = PNG): FeedbackImage => ({
  kind,
  fileName,
  format: 'png',
  bytes,
});

export const report = (extra: Partial<FeedbackReport> = {}): FeedbackReport => ({
  submissionId: SUBMISSION_ID,
  productKey: 'demo-app',
  type: 'bug',
  severity: 'error',
  title: 'Save button does nothing',
  description: 'Press save. Nothing happens.',
  images: [],
  systemInfo: [['page', '/settings']],
  sender: null,
  ...extra,
});

export function sequence(prefix = 'file'): () => string {
  let n = 0;
  return () => `${prefix}-${(n += 1)}`;
}
