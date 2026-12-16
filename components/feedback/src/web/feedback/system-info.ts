/** Technical details the user sees before sending and may leave out: nothing that names the user, no query strings. */
export function collectSystemInfo(extra: Readonly<Record<string, string>> = {}): Record<string, string> {
  const dark = typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
  return {
    ...extra,
    page: window.location.pathname,
    userAgent: navigator.userAgent,
    language: navigator.language,
    viewport: `${window.innerWidth}x${window.innerHeight}`,
    pixelRatio: String(window.devicePixelRatio),
    colorScheme: dark ? 'dark' : 'light',
    timeZone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    online: String(navigator.onLine),
    time: new Date().toISOString(),
  };
}

const ID_SEGMENT = /^(?:\d+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,})$/i;

/** For a report without a sender: record ids in the page path, which could point back to the user, are masked. */
export function withoutIds(info: Readonly<Record<string, string>>): Readonly<Record<string, string>> {
  const page = info['page'];
  if (page === undefined) return info;
  return { ...info, page: page.split('/').map((part) => (ID_SEGMENT.test(part) ? ':id' : part)).join('/') };
}
