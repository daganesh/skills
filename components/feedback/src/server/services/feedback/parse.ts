// Turns an untrusted request body into a `FeedbackReport`, or throws `invalid` with the list of problems.
import {
  FEEDBACK_DEFAULT_SEVERITY,
  FEEDBACK_LIMITS,
  FEEDBACK_SEVERITIES,
  FEEDBACK_SYSTEM_INFO_KEY_PATTERN,
  FEEDBACK_TYPES,
} from '../../ports/feedback/index.ts';
import type { FeedbackImage, FeedbackReport, FeedbackSender } from '../../ports/feedback/index.ts';
import { FeedbackError } from './errors.ts';
import type { FeedbackIssue } from './errors.ts';
import { IMAGE_EXTENSIONS, detectImageFormat } from './image-format.ts';

const ID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const BASE64_PATTERN = /^[A-Za-z0-9+/]+={0,2}$/;
const REQUEST_KEYS = [
  'id', 'type', 'severity', 'title', 'description', 'screenshot', 'images', 'systemInfo', 'includeSender',
];
// System info names (lower-cased) that would pass off typed values as the sender's details.
const SENDER_NAMES = ['sender', 'sendername', 'senderemail', 'name', 'email', 'username', 'useremail'];
const IMAGE_KEYS = ['data'];

export interface ParseContext {
  readonly productKey: string;
  readonly newId: () => string; // names the image files
  readonly sender: FeedbackSender | null; // from the host; attached only if the user asked
}

type Fields = Readonly<Record<string, unknown>>;

const isObject = (value: unknown): value is Fields =>
  typeof value === 'object' && value !== null && !Array.isArray(value);

const oneOf = <T extends string>(list: readonly T[], value: unknown): T | null =>
  list.find((item) => item === value) ?? null;

export function parseFeedbackRequest(body: unknown, context: ParseContext): FeedbackReport {
  const issues: FeedbackIssue[] = [];
  const problem = (path: string, message: string): void => void issues.push({ path, message });
  if (!isObject(body)) throw new FeedbackError('invalid', { issues: [{ path: '', message: 'Expected an object.' }] });
  for (const key of Object.keys(body)) if (!REQUEST_KEYS.includes(key)) problem(key.slice(0, 40), 'Unknown field.');

  const id = typeof body['id'] === 'string' && ID_PATTERN.test(body['id']) ? body['id'].toLowerCase() : null;
  if (id === null) problem('id', 'Expected a uuid.');
  const type = oneOf(FEEDBACK_TYPES, body['type']);
  if (type === null) problem('type', 'Unknown feedback type.');
  const severity = body['severity'] === undefined ? null : oneOf(FEEDBACK_SEVERITIES, body['severity']);
  if (body['severity'] !== undefined && severity === null) problem('severity', 'Unknown severity.');

  const text = (name: 'title' | 'description', max: number, clean: (raw: string) => string): string => {
    const raw = body[name];
    const value = typeof raw === 'string' ? clean(raw) : '';
    if (value === '') problem(name, 'Required.');
    else if (value.length > max) problem(name, `At most ${max} characters.`);
    return value;
  };
  const title = text('title', FEEDBACK_LIMITS.titleMaxLength, (raw) => raw.replace(/\s+/g, ' ').trim());
  const description = text('description', FEEDBACK_LIMITS.descriptionMaxLength, (raw) => raw.trim());

  const image = (value: unknown, path: string, kind: FeedbackImage['kind']): FeedbackImage | null => {
    const data = isObject(value) && Object.keys(value).every((key) => IMAGE_KEYS.includes(key)) ? value['data'] : null;
    if (typeof data !== 'string') {
      problem(path, 'Expected an image.');
      return null;
    }
    // The length is checked first, so an oversized value is never run through the pattern or decoded.
    if (data.length > FEEDBACK_LIMITS.imageMaxBase64Length) {
      problem(path, 'The image is too large.');
      return null;
    }
    if (data.length % 4 !== 0 || !BASE64_PATTERN.test(data)) {
      problem(path, 'The image is not valid base64.');
      return null;
    }
    const bytes = Buffer.from(data, 'base64');
    if (bytes.length > FEEDBACK_LIMITS.imageMaxBytes) {
      problem(path, 'The image is too large.');
      return null;
    }
    const format = detectImageFormat(bytes);
    if (format === null) {
      problem(path, 'Only PNG, JPEG and WebP images are accepted.');
      return null;
    }
    return { kind, format, fileName: `${context.newId()}.${IMAGE_EXTENSIONS[format]}`, bytes };
  };

  const images: FeedbackImage[] = [];
  const add = (found: FeedbackImage | null): void => {
    if (found !== null) images.push(found);
  };
  if (body['screenshot'] !== undefined) add(image(body['screenshot'], 'screenshot', 'screenshot'));
  const attachments = body['images'];
  if (attachments !== undefined) {
    if (!Array.isArray(attachments)) problem('images', 'Expected a list.');
    else if (attachments.length > FEEDBACK_LIMITS.attachmentsMax) {
      problem('images', `At most ${FEEDBACK_LIMITS.attachmentsMax} images.`);
    } else attachments.forEach((value, i) => add(image(value, `images.${i}`, 'attachment')));
  }

  const includeSender = body['includeSender'];
  if (includeSender !== undefined && typeof includeSender !== 'boolean') problem('includeSender', 'Expected true or false.');

  const systemInfo: [string, string][] = [];
  const info = body['systemInfo'];
  if (info !== undefined) {
    if (!isObject(info)) problem('systemInfo', 'Expected an object.');
    else if (Object.keys(info).length > FEEDBACK_LIMITS.systemInfoMaxKeys) problem('systemInfo', 'Too many fields.');
    else {
      for (const [key, value] of Object.entries(info)) {
        if (!FEEDBACK_SYSTEM_INFO_KEY_PATTERN.test(key) || typeof value !== 'string') {
          problem('systemInfo', 'Expected names made of letters and digits, with text values.');
          break;
        }
        if (SENDER_NAMES.includes(key.toLowerCase())) {
          problem(`systemInfo.${key}`, 'The sender is known to the server and cannot be supplied.');
          break;
        }
        systemInfo.push([key, value.slice(0, FEEDBACK_LIMITS.systemInfoValueMaxLength)]);
      }
    }
  }

  if (issues.length > 0 || id === null || type === null) throw new FeedbackError('invalid', { issues });
  return {
    submissionId: id,
    productKey: context.productKey,
    type,
    severity: type === 'bug' ? (severity ?? FEEDBACK_DEFAULT_SEVERITY) : null,
    title,
    description,
    images,
    systemInfo,
    sender: includeSender === true ? context.sender : null,
  };
}
