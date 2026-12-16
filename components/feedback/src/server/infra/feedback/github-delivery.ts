// Feedback as GitHub issues. The token stays on the server: users need no GitHub account.
//   - Images are committed to a side branch, under `<product key>/`, and linked from the issue.
//   - Without a token the user gets a prefilled "new issue" link instead.
//   - Redirects are not followed, GitHub's replies are never forwarded, and only a step name and a status are logged.
// The token needs, on this one repository: Issues (read and write) and Contents (read and write).
import type {
  FeedbackDelivery,
  FeedbackImage,
  FeedbackLogger,
  FeedbackReport,
} from '../../ports/feedback/index.ts';
import { GITHUB_REPO_PATTERN } from './env.ts';
import { PRODUCT_LABEL_PREFIX, issueBody, issueLabels, issueTitle, prefilledIssueUrl } from './github-text.ts';
import type { StoredImage } from './github-text.ts';

export const GITHUB_API_URL = 'https://api.github.com';
export const GITHUB_WEB_URL = 'https://github.com';
export const GITHUB_API_VERSION = '2026-03-10';
export const FEEDBACK_ASSET_BRANCH = 'feedback-assets';
export const GITHUB_TIMEOUT_MS = 10_000;
export const GITHUB_COMMIT_ATTEMPTS = 3; // a commit answers 409 when another one moved the branch
const USER_AGENT = 'in-app-feedback';
const LABEL_COLOR = 'ededed';
const LOG_MESSAGE = 'feedback_github';
const FILE_NAME_PATTERN = /^[A-Za-z0-9-]+\.(png|jpg|webp)$/;
const LOOPBACK_HOSTS = ['127.0.0.1', 'localhost', '[::1]'];

export interface GitHubFeedbackOptions {
  readonly repo: string; // `owner/name`; there is no default
  readonly token: string | null;
  readonly logger?: FeedbackLogger;
  readonly fetch?: typeof fetch;
  /** For a local stand-in in tests: https, or http on a loopback address. */
  readonly apiUrl?: string;
  readonly webUrl?: string;
  readonly timeoutMs?: number;
}

interface Reply {
  readonly status: number;
  readonly json: unknown;
}

const field = (value: unknown, name: string): unknown =>
  typeof value === 'object' && value !== null ? (value as Record<string, unknown>)[name] : undefined;

/** Label names in a reply (an issue's `labels`, or the list "add labels" answers). GitHub ignores their case. */
const labelNames = (labels: unknown): string[] =>
  Array.isArray(labels) ? labels.map((label) => String(field(label, 'name') ?? label).toLowerCase()) : [];

/** The token goes only to an https address, or to this machine. */
function safeApiUrl(raw: string): string {
  const url = new URL(raw);
  if (url.protocol !== 'https:' && !(url.protocol === 'http:' && LOOPBACK_HOSTS.includes(url.hostname))) {
    throw new Error('the GitHub API address must use https');
  }
  return raw.replace(/\/+$/, '');
}

export function createGitHubFeedbackDelivery(options: GitHubFeedbackOptions): FeedbackDelivery {
  const { repo, token, logger } = options;
  if (!GITHUB_REPO_PATTERN.test(repo)) throw new Error('the repository must look like owner/name'); // it goes into paths
  const apiUrl = safeApiUrl(options.apiUrl ?? GITHUB_API_URL);
  const webUrl = options.webUrl ?? GITHUB_WEB_URL;

  if (token === null) {
    return {
      mode: 'link',
      deliver: async (report) => ({ mode: 'link', url: prefilledIssueUrl(webUrl, repo, report) }),
    };
  }

  const knownLabels = new Set<string>();
  const warn = (step: string, status: number | null): void => logger?.warn(LOG_MESSAGE, { step, status });

  /** One call to GitHub, or null when no answer came. The caller decides which statuses are a success. */
  async function call(step: string, method: string, path: string, body?: unknown): Promise<Reply | null> {
    const fetchImpl = options.fetch ?? globalThis.fetch;
    try {
      const response = await fetchImpl(`${apiUrl}/repos/${repo}${path}`, {
        method,
        redirect: 'manual', // a redirect is a failure: the token is never sent anywhere else
        signal: AbortSignal.timeout(options.timeoutMs ?? GITHUB_TIMEOUT_MS),
        headers: {
          Accept: 'application/vnd.github+json',
          Authorization: `Bearer ${token}`,
          'X-GitHub-Api-Version': GITHUB_API_VERSION,
          'User-Agent': USER_AGENT,
          ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
        },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
      const text = await response.text();
      let json: unknown;
      try {
        json = JSON.parse(text);
      } catch {
        json = undefined;
      }
      return { status: response.status, json };
    } catch {
      warn(step, null); // never the error itself: its message may quote the request
      return null;
    }
  }

  /** `call`, logging any status outside `accepted`. */
  async function expect(
    accepted: readonly number[],
    step: string,
    method: string,
    path: string,
    body?: unknown,
  ): Promise<Reply | null> {
    const reply = await call(step, method, path, body);
    if (reply === null) return null;
    if (accepted.includes(reply.status)) return reply;
    warn(step, reply.status);
    return null;
  }

  /** The side branch exists, or was just created from the default branch. */
  async function ensureAssetBranch(): Promise<boolean> {
    const existing = await expect([200, 404], 'read asset branch', 'GET', `/git/ref/heads/${FEEDBACK_ASSET_BRANCH}`);
    if (existing === null) return false;
    if (existing.status === 200) return true;
    const meta = await expect([200], 'read repository', 'GET', '');
    const branch = field(meta?.json, 'default_branch');
    if (typeof branch !== 'string') return false;
    const encoded = branch.split('/').map(encodeURIComponent).join('/');
    const base = await expect([200], 'read default branch', 'GET', `/git/ref/heads/${encoded}`);
    const sha = field(field(base?.json, 'object'), 'sha');
    if (typeof sha !== 'string') return false;
    // 422: another report created it in the meantime.
    const made = await expect([201, 422], 'create asset branch', 'POST', '/git/refs', {
      ref: `refs/heads/${FEEDBACK_ASSET_BRANCH}`,
      sha,
    });
    return made !== null;
  }

  async function storeImage(report: FeedbackReport, image: FeedbackImage): Promise<StoredImage | null> {
    if (!FILE_NAME_PATTERN.test(image.fileName)) return null;
    const file = `${report.productKey}/${image.fileName}`;
    const content = Buffer.from(image.bytes).toString('base64');
    for (let attempt = 1; attempt <= GITHUB_COMMIT_ATTEMPTS; attempt += 1) {
      const accepted = attempt < GITHUB_COMMIT_ATTEMPTS ? [201, 409] : [201];
      const reply = await expect(accepted, 'commit image', 'PUT', `/contents/${file}`, {
        message: `Image for feedback ${report.submissionId}`,
        content,
        branch: FEEDBACK_ASSET_BRANCH,
      });
      if (reply === null) return null;
      if (reply.status === 201) {
        return { kind: image.kind, url: `${webUrl}/${repo}/raw/${FEEDBACK_ASSET_BRANCH}/${file}` };
      }
    }
    return null;
  }

  // Commits to one branch run one after another, across reports: GitHub rejects concurrent ones.
  let commits: Promise<unknown> = Promise.resolve();
  function storeImages(report: FeedbackReport): Promise<StoredImage[]> {
    const run = commits.then(async () => {
      const stored: StoredImage[] = [];
      if (report.images.length === 0 || !(await ensureAssetBranch())) return stored;
      for (const image of report.images) {
        const done = await storeImage(report, image); // a missing image never stops the report
        if (done !== null) stored.push(done);
      }
      return stored;
    });
    commits = run.catch(() => undefined);
    return run;
  }

  /** Creates labels that are missing (422: it exists), so that setting them on the issue cannot depend on GitHub. */
  async function ensureLabels(labels: readonly string[]): Promise<void> {
    for (const name of labels) {
      if (knownLabels.has(name)) continue;
      const reply = await expect([201, 422], 'create label', 'POST', '/labels', { name, color: LABEL_COLOR });
      if (reply !== null) knownLabels.add(name);
    }
  }

  /** GitHub drops labels silently when it will not set them, so the answer is checked and the labels added again. */
  async function confirmLabels(issue: number, applied: unknown, wanted: readonly string[]): Promise<void> {
    const have = labelNames(applied);
    const missing = wanted.filter((name) => !have.includes(name.toLowerCase()));
    if (missing.length === 0) return;
    for (const name of missing) knownLabels.delete(name);
    const reply = await expect([200], 'add labels', 'POST', `/issues/${issue}/labels`, { labels: missing });
    const added = labelNames(reply?.json);
    if (missing.some((name) => name.startsWith(PRODUCT_LABEL_PREFIX) && !added.includes(name.toLowerCase()))) {
      warn('product label missing', reply?.status ?? null);
    }
  }

  return {
    mode: 'direct',
    async deliver(report) {
      const stored = await storeImages(report);
      const failed = report.images.length - stored.length;
      const labels = issueLabels(report);
      await ensureLabels(labels);
      const created = await expect([201], 'create issue', 'POST', '/issues', {
        title: issueTitle(report),
        body: issueBody(report, { stored, failed }),
        labels,
      });
      const issue = field(created?.json, 'number');
      if (created === null || typeof issue !== 'number') throw new Error('the issue was not created');
      await confirmLabels(issue, field(created.json, 'labels'), labels);
      return { mode: 'direct', imagesFailed: failed };
    },
  };
}
