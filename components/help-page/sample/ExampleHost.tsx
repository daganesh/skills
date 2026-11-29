// An example host: it mounts the help centre at `/help`, follows the browser's address, and gives the explorer a safe
// list and a request function. Copy it and replace the sample content with your own.
import { useEffect, useMemo, useState } from 'react';
import { HelpCentre } from '../src/index.ts';
import type { HelpConfig, HelpRequest, HelpResponse } from '../src/index.ts';
import { ENGLISH_HELP_STRINGS } from '../src/strings.en.ts';
import { SAMPLE_DOCUMENT, SAMPLE_NAV } from './sample.ts';

const BASE_PATH = '/help';
// Only reads with no side effect belong here: nothing that writes, sends, exports or has its own limit.
const SAFE_OPERATIONS = ['listNotes', 'getNote'];

/** The request function: it fixes the method, refuses redirects and sends the signed-in session. */
async function send({ path }: HelpRequest): Promise<HelpResponse> {
  const response = await fetch(path, {
    method: 'GET',
    credentials: 'same-origin',
    redirect: 'error',
    headers: { Accept: 'application/json' },
  });
  return { status: response.status, body: await response.text() };
}

// Defined once, outside the component: a new function would load the document again.
const loadDocument = async () => SAMPLE_DOCUMENT;

export function ExampleHost() {
  const [location, setLocation] = useState(() => window.location.pathname + window.location.hash);
  useEffect(() => {
    const read = (): void => setLocation(window.location.pathname + window.location.hash);
    window.addEventListener('popstate', read);
    return () => window.removeEventListener('popstate', read);
  }, []);

  const config = useMemo<HelpConfig>(
    () => ({
      basePath: BASE_PATH,
      nav: SAMPLE_NAV,
      loadDocument,
      strings: ENGLISH_HELP_STRINGS,
      publicUrl: window.location.origin,
      navigate: (href) => {
        window.history.pushState(null, '', href);
        window.scrollTo(0, 0);
        setLocation(window.location.pathname + window.location.hash);
      },
      resolveLink: (href) => (href === 'app:notes' ? { href: '/notes' } : undefined),
      explorer: { allow: SAFE_OPERATIONS, send },
    }),
    [],
  );

  const [pathname = '', hash = ''] = location.split('#');
  const path = pathname.startsWith(BASE_PATH) ? pathname.slice(BASE_PATH.length) : '';
  return <HelpCentre config={config} path={path} hash={hash === '' ? '' : `#${hash}`} />;
}
