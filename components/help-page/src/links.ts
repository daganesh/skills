const SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const ALLOWED_SCHEME = /^(https?|mailto):/i;
// Spaces, control characters and backslashes change how a browser reads an address.
const UNSAFE_CHARACTER = /[\s\\\p{Cc}\p{Cf}]/u;

/** `href` when it is a path on this site, an anchor, or an `http`, `https` or `mailto` address; otherwise null. */
export function safeHref(href: string): string | null {
  if (href === '' || UNSAFE_CHARACTER.test(href)) return null;
  if (SCHEME.test(href)) return ALLOWED_SCHEME.test(href) ? href : null;
  if (href.startsWith('//')) return null; // another site, without saying so
  return href.startsWith('/') || href.startsWith('#') ? href : null;
}

export const isExternal = (href: string): boolean => SCHEME.test(href);
