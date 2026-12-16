// The two server variables of the GitHub delivery. There is no default repository.
export const FEEDBACK_REPO_ENV = 'GITHUB_FEEDBACK_REPO'; // owner/name
export const FEEDBACK_TOKEN_ENV = 'GITHUB_FEEDBACK_TOKEN'; // secret

// The owner as GitHub allows it; a name of letters, digits, `.`, `_` and `-` that is not `.` or `..`.
export const GITHUB_REPO_PATTERN = /^[A-Za-z0-9][A-Za-z0-9-]{0,38}\/(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}$/;
// Visible ASCII only. Anything else would be rejected by fetch with an error message quoting the header.
const TOKEN_PATTERN = /^[\x21-\x7E]{1,255}$/;

export interface GitHubFeedbackConfig {
  readonly repo: string;
  readonly token: string | null; // null = prefilled links
}

export interface FeedbackEnv {
  readonly github: GitHubFeedbackConfig | null; // null = feedback is off
  readonly problems: readonly string[]; // refuse to start; values are never echoed
  readonly warnings: readonly string[];
}

export function readFeedbackEnv(env: Readonly<Record<string, string | undefined>>): FeedbackEnv {
  const repo = env[FEEDBACK_REPO_ENV]?.trim() ?? '';
  const token = env[FEEDBACK_TOKEN_ENV]?.trim() ?? '';
  const problems: string[] = [];
  if (repo !== '' && !GITHUB_REPO_PATTERN.test(repo)) problems.push(`${FEEDBACK_REPO_ENV} must look like owner/name`);
  if (token !== '' && !TOKEN_PATTERN.test(token)) problems.push(`${FEEDBACK_TOKEN_ENV} has characters a token cannot have`);
  const warnings = repo === '' && token !== '' ? [`${FEEDBACK_TOKEN_ENV} is set without ${FEEDBACK_REPO_ENV}`] : [];
  const github = repo === '' || problems.length > 0 ? null : { repo, token: token === '' ? null : token };
  return { github, problems, warnings };
}
