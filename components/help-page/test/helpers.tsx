import { cleanup, render } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, vi } from 'vitest';
import { HelpCentre } from '../src/index.ts';
import type { HelpConfig, HelpResponse } from '../src/index.ts';
import { ENGLISH_HELP_STRINGS } from '../src/strings.en.ts';
import { SAMPLE_DOCUMENT, SAMPLE_NAV } from '../sample/sample.ts';

afterEach(cleanup);

export const NOTE_ID = '11111111-1111-4111-8111-111111111111';

export function renderHelp(path = '', overrides: Partial<HelpConfig> = {}, response: HelpResponse = { status: 200, body: '{"ok":true}' }) {
  const send = vi.fn(async () => response);
  const navigated = vi.fn<(href: string) => void>();
  const config: Omit<HelpConfig, 'navigate'> = {
    basePath: '/help',
    nav: SAMPLE_NAV,
    loadDocument: async () => SAMPLE_DOCUMENT,
    strings: ENGLISH_HELP_STRINGS,
    publicUrl: 'https://example.com',
    explorer: { allow: ['listNotes', 'getNote', 'getTag', 'createNote', 'deleteNote'], send },
    ...overrides,
  };
  function Host() {
    const [href, setHref] = useState(`/help/${path}`);
    const [pathname, hash = ''] = href.split('#');
    // One stable object per render is enough: the loaders and the tree come from `config`, which never changes.
    return (
      <HelpCentre
        config={{
          ...config,
          navigate: (next) => {
            navigated(next);
            setHref(next);
          },
        }}
        path={(pathname ?? '').replace(/^\/help\/?/, '')}
        hash={hash === '' ? '' : `#${hash}`}
      />
    );
  }
  return { ...render(<Host />), send, navigated };
}
