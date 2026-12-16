import { describe, expect, it } from 'vitest';
import { readFeedbackEnv } from '../../src/server/infra/feedback/index.ts';

const TOKEN = 'not-a-real-token-0123456789';

describe('feedback environment', () => {
  it('FE1 without a repository feedback is off, with no default and no problem', () => {
    expect(readFeedbackEnv({})).toEqual({ github: null, problems: [], warnings: [] });
    expect(readFeedbackEnv({ GITHUB_FEEDBACK_REPO: '  ' }).github).toBeNull();
  });

  it('FE2 a token without a repository is reported, without its value', () => {
    const env = readFeedbackEnv({ GITHUB_FEEDBACK_TOKEN: TOKEN });
    expect(env.github).toBeNull();
    expect(env.problems).toEqual([]);
    expect(env.warnings).toEqual(['GITHUB_FEEDBACK_TOKEN is set without GITHUB_FEEDBACK_REPO']);
  });

  it('FE3 a repository alone means prefilled links; with a token the server files the issue', () => {
    expect(readFeedbackEnv({ GITHUB_FEEDBACK_REPO: 'acme/feedback' }).github).toEqual({ repo: 'acme/feedback', token: null });
    expect(readFeedbackEnv({ GITHUB_FEEDBACK_REPO: ' acme/.github ', GITHUB_FEEDBACK_TOKEN: ` ${TOKEN}\n` }).github).toEqual({
      repo: 'acme/.github',
      token: TOKEN,
    });
  });

  it.each(['acme', 'acme/', '/repo', 'a/b/c', 'acme/..', 'acme/.', 'ac me/repo', 'acme/re?po', 'https://github.com/a/b'])(
    'FE4 refuses the repository %j without echoing it',
    (repo) => {
      const env = readFeedbackEnv({ GITHUB_FEEDBACK_REPO: repo });
      expect(env.github).toBeNull();
      expect(env.problems).toEqual(['GITHUB_FEEDBACK_REPO must look like owner/name']);
    },
  );

  it.each(['two words', 'line\nbreak', 'téken', 'x'.repeat(256)])('FE5 refuses a token that cannot be a header', (token) => {
    const env = readFeedbackEnv({ GITHUB_FEEDBACK_REPO: 'acme/feedback', GITHUB_FEEDBACK_TOKEN: token });
    expect(env.github).toBeNull();
    expect(env.problems).toEqual(['GITHUB_FEEDBACK_TOKEN has characters a token cannot have']);
  });
});
