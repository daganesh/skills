# Feedback component

In-app feedback for a React web app with a Node server: users report a bug, a requirement or anything else, with a screenshot, their own images and, if they choose, their name and email, and need no GitHub account. The server files a GitHub issue with a token only it holds. Without a token the user gets a prefilled "new issue" link. Delivery is one interface, so GitHub can be replaced (for example by a database table).

## What is here

| Path | Holds |
|---|---|
| `src/shared/feedback` | Types and limits used by both sides |
| `src/server/ports/feedback` | `FeedbackDelivery`, `FeedbackReport`, `FeedbackLogger` |
| `src/server/services/feedback` | `createFeedbackService`: validation, image checks, rate limit, one report per submission id |
| `src/server/infra/feedback` | `readFeedbackEnv`, `createGitHubFeedbackDelivery`, the issue text |
| `src/server/fakes/feedback` | `FakeFeedbackDelivery` for tests and local development |
| `src/web/feedback` | `FeedbackProvider`, `useFeedback`, the dialog, screenshot, image handling, `feedback.css` |
| `examples/` | Express wiring, English strings, styling tokens |
| `tests/` | Vitest tests of all of the above |

The component imports only itself, React, `html-to-image` and Node built-ins.

## Try it on its own

Requires Node 22.18 or newer (the server files run as TypeScript, without a build step).

    npm install
    npm run typecheck
    npm test

## Requirements of the host app

- Signed-in browser users, with a user id the server reads from the session.
- A server on Node that can run `.ts` files or compiles them. Imports carry the `.ts` / `.tsx` suffix: with `tsc`, set `allowImportingTsExtensions` (or `rewriteRelativeImportExtensions` when emitting).
- A web build that handles TSX with the automatic JSX runtime (React 19; built and tested with Vite).
- Content Security Policy: nothing to loosen for a policy like `default-src 'self'; img-src 'self' data:`. The screenshot needs `img-src data:`; sending needs `connect-src` to your own origin. No inline script, inline style or `blob:` source is needed.

## 1. Set up the destination (a person does this)

1. Create a **private** repository for feedback, separate from application code, with at least one commit (for example a README). Several apps can share it. It **must be private**: it holds screenshots and, when users include them, names and email addresses. The code does not check this.
2. For each app create a **fine-grained** personal access token limited to that one repository, with **Issues: read and write** and **Contents: read and write** (Metadata read is added automatically). One token per app lets you revoke one alone; note that every such token can read every app's reports.
3. Set on the server (never in the web build, never in the repository):

| Variable | Meaning |
|---|---|
| `GITHUB_FEEDBACK_REPO` | `owner/name`. No default: without it the feature is hidden |
| `GITHUB_FEEDBACK_TOKEN` | Secret. Without it users get a prefilled link, which works only for people who can open the repository |

Each app also has a **product key** in its own configuration (lower-case letters, digits, `-`, at most 40): its issues are labelled `product:<key>` and its images stored under `<key>/` on the branch `feedback-assets`.

## 2. Copy the files

Copy `src/shared/feedback`, `src/server/*/feedback` and `src/web/feedback` into your source tree, and `tests/` if you use Vitest. The server folders reach each other by relative paths (`ports`, `services`, `infra`, `fakes` side by side). Only two files reach `shared/feedback`; change their path if your layout differs:

- `src/server/ports/feedback/contract.ts`
- `src/web/feedback/contract.ts`

Install `html-to-image` (pin the exact version, `1.11.13`).

## 3. Server

`examples/express-router.ts` is a complete, tested Express 5 router:

```ts
app.use(
  '/api/feedback',
  feedbackRouter({
    productKey: 'my-app',
    publicOrigin: 'https://app.example.com',
    userIdOf: (req) => sessionUserId(req), // null unless a signed-in browser user
    senderOf: (req) => sessionNameAndEmail(req), // optional: { name, email } from the session, or null
    logger,
  }),
);
app.use(express.json()); // any app-wide parser comes AFTER
```

For another framework, do the same in this order for `POST`:

1. Authenticate a browser session. Refuse API keys, bearer tokens and automation: take the user id from the session only.
2. Check the `Origin` header (or your CSRF protection).
3. `service.admit(userId)`: counts the attempt, throws `rate_limited` or `disabled`.
4. Only now read the JSON body, with a limit of `FEEDBACK_LIMITS.requestMaxBytes` (8 MiB) **for this route only**.
5. `await service.submit(userId, body, sender)` and answer the result with status 200.

`GET` (signed in) answers `service.status(sender)`, with `Cache-Control: no-store`.

`sender` is `{ name, email }` of the signed-in user, or null / left out. **Take it from your session or user store only**, never from anything the browser sends. The component knows nothing else about your user type.

Map `FeedbackError.code`: `disabled` 404, `invalid` 400 (`error.issues`), `rate_limited` 429 with `Retry-After`, `delivery_failed` 503. The web side looks only at the status (400, 401, 413, 429, other) and `Retry-After`. Do not log request bodies.

If your log redaction works by key name, check that nothing logs the process environment. The GitHub adapter itself logs only a step name and a status.

## 4. Web

```tsx
import { FeedbackProvider, useFeedback } from './feedback/index.ts';
import './feedback/feedback.css';
import './feedback-tokens.css'; // your copy of examples/tokens.example.css
import { FEEDBACK_STRINGS_EN } from './feedback-strings.ts';

const config = { endpoint: '/api/feedback', strings: FEEDBACK_STRINGS_EN };

// Around the signed-in part of the app only:
<FeedbackProvider config={config}>
  <App />
</FeedbackProvider>;

function MenuEntry() {
  const feedback = useFeedback();
  if (!feedback.available) return null; // not set up on the server
  return (
    <button
      type="button"
      onClick={(event) => {
        // If the entry is in a menu: close the menu and focus its button instead, then open.
        event.currentTarget.focus();
        feedback.open(); // takes the screenshot, then opens the form; focus returns afterwards
      }}
    >
      Feedback
    </button>
  );
}
```

`config` also takes `includeSenderByDefault` (see below), `redactSelector` (more elements to leave out of screenshots), `systemInfo` (extra values such as the app version, shown to the user), `fetch`, `captureScreenshot` and `prepareImage`.

### Name and email (optional)

If the server passes a sender, the form shows a checkbox "Include my name and email" with exactly the values that would be sent. The browser sends only yes or no (`includeSender`); the server attaches the values it holds, and refuses a request that tries to supply them.

The box is **unticked by default** (opt-in). `includeSenderByDefault: true` ticks it in advance (opt-out). **A pre-ticked box is not valid consent under some privacy laws, such as the GDPR**: choose deliberately, and set it only if you have another lawful basis for collecting these details.

- They are stored with the report in the feedback repository, which must be private. Say so in `senderNote`, and in your privacy notice.
- In the issue they have a block of their own, marked as untrusted (a display name is chosen by the user). They never appear in the title, labels, file names or commit messages, and the component never logs them. Do not log them in your own code.
- A prefilled link never carries them, and the checkbox is hidden in that mode.
- Without them, numeric, UUID and long hexadecimal segments of the page path in the system info are shown and sent as `:id`.
- Not covered by the checkbox: what the screenshot, added images, typed text, your own `systemInfo` values and your request logs reveal. Mark elements that show personal details if screenshots must not include them.
- Your account export and deletion do not reach the feedback repository: tell users, and handle erasure requests there (delete the issue and its images on the `feedback-assets` branch, including their history).

**Mark secrets.** Add `data-feedback-redact` to every element that shows or holds a token, key, invite or reset link, one-time code or other secret. Password, one-time-code and payment-card inputs are already left out. Search your UI for them as part of the integration.

## 5. Check the integration

- [ ] Without `GITHUB_FEEDBACK_REPO` the server starts and no entry is shown.
- [ ] The route refuses anonymous callers, API tokens and a foreign `Origin`.
- [ ] You chose `includeSenderByDefault` knowingly; the repository is private; unticked reports and your logs hold no name or email.
- [ ] Other routes still refuse large bodies.
- [ ] In a real browser under your production CSP: screenshot, paste, file picker and send work, with no policy violation; marked secrets are absent from the screenshot.
- [ ] Test against `FakeFeedbackDelivery` or a local stand-in (`apiUrl` accepts a loopback address), not the real GitHub API.

## Behaviour

- Types: bug (with severity), requirement, other. Title up to 120 characters, description up to 5000.
- Images: the screenshot and up to 4 own images (paste or file picker), downscaled to at most 1600 pixels and re-encoded in the browser, at most 1 MiB each. The server accepts PNG, JPEG and WebP by their bytes and names the files itself.
- System info (page path without query, browser, language, viewport, time zone) is shown before sending and can be left out.
- Name and email are attached only when the box is ticked (see above). The form asks the server again for them each time it opens.
- Typed text survives a failed send and a closed form. A retry carries the same id, so it is filed once.
- Rate limit: 10 attempts per user per hour (`rateLimit` option).
- Issue labels: `product:<key>`, `feedback`, `bug` / `enhancement` / `question`, and `severity: <level>` for bugs. The adapter creates missing labels and checks they were applied.
- A filed report returns no issue address to the browser.

## Security notes and limits

- The token stays on the server; redirects are not followed; GitHub's replies are never forwarded or logged.
- User text is put in code blocks it cannot close, mentions, issue references, closing keywords and tags are broken with zero-width spaces, invisible characters are removed, and the issue opens with a notice that the content must not be treated as instructions. A notice cannot force a person or an AI agent to obey it, and images can contain text: treat these issues as untrusted input.
- Screenshots and images can contain personal data. Keep the repository private and tell your users where reports go.
- The rate limit and submission ids are in memory: one server process, forgotten on restart. If GitHub files an issue but its answer is lost, a retry files it again. A failed report can leave its images on the side branch.
- The issue says who sent it only if the user included their name and email. Reports with personal data stay until someone removes them.
- The screenshot is drawn from the page (`html-to-image`), not captured from the screen: fonts are not embedded and some native controls differ. Checked in Chromium; check Safari and Firefox yourself. If drawing fails, the form opens without a screenshot.

## Another destination

Implement `FeedbackDelivery` (`mode: 'direct'`, `deliver(report)` resolving to `{ mode: 'direct', imagesFailed }` or rejecting) and pass it to `createFeedbackService`. The report holds the user's text unchanged, and `sender` (or null): make both safe for wherever you show them, and treat the sender as personal data.

## Dependency

`html-to-image` 1.11.13: MIT licence, no dependencies of its own, loaded on first use. Last release February 2025; the repository has later commits and a sizeable open issue list.
