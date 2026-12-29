# /toolkit:security

`/toolkit:security` holds rules for code that decides who may do what, or that handles secrets and untrusted content.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:security` |
| Loads by itself | Yes, when you write or change code for access, sign-in, tokens, personal data, webhooks, downloads or shell commands |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/security/SKILL.md) |

## When to use it

Use it when you write or change such code, in any language, and as a checklist when you review it.

It is not for scanning a whole branch for vulnerabilities, which the built-in `/security-review` does.

## The rules

Claude applies the rules that the change touches. In a review it says who sends what and what they get.

A skill of yours can add to this one, not replace it. In `/toolkit:plan`, `/toolkit:develop`, `/toolkit:write-tests` and
the agents that write or review, yours wins where the two differ, see
[a skill about a subject](https://robertgontarski.github.io/toolkit/guides/own-skills/#a-subject).

- A hole that the change opens is closed in the same change, because a hole that is only listed stays open.
- A hole that was there before goes into the summary, and a fix is the smallest thing that works, without settings or
  filters nobody asked for, so that the change stays what you asked for.

### Who may do what

- The owner or tenant stands in the query itself on every path to an object, lists, exports and downloads too, because one
  path without it shows the data of others.
- Each new path is tested as a user of another tenant and with too low a role, and someone else's object answers like a
  missing one, so that nobody learns that it exists.
- A rule about a record covers its parts too, because a paid invoice that cannot change must keep its lines and
  attachment.
- Before data is moved or merged, Claude checks who already sees the target, shared links included, because moving
  changes who sees it.
- Whatever is granted can be withdrawn, with a decision on the links and tokens a person made, or access goes on after it
  was taken away.
- A queued export checks the right again when it runs and on download, because the right may be gone by then.
- The fields a client may set are listed, without owner, role, price or status, or a client sets them itself.
- Nobody grants or removes a role above their own, and "the last admin stays" is checked under a lock, or two admins can
  remove each other.
- A sign-in e-mail address changes only after the new one confirms it and the old one is told, so that nobody takes an
  account over in silence.
- A cache of personal data has the user in its key and the response says `private` or `no-store`, because a cookie alone
  does not stop a shared cache.

### Accounts and sessions

- Sign-in and a second factor give a new session id, and a changed password or a new second factor ends the other
  sessions and reset links, so that somebody who already holds one loses it.
- A long-lived token or a change of how one signs in needs a fresh sign-in, because an open session is not proof enough.
- Before a session is created, the account row is locked and the stored hash compared again, because the password can
  change while the slow check runs.
- An attempt is counted before the secret is checked, in one statement, or parallel requests pass the limit.
- For every limit Claude asks who can fill it and who is then shut out, or one stranger locks the owner out.
- A one-time token is used up in the transaction of its action and opening the link changes nothing, because mail
  scanners open links too.
- The link is built from a configured base URL and not from the `Host` header, because the sender chooses that header.
- For a signed token the verifier fixes the algorithm and the keys and checks issuer, audience and expiry, or the token
  decides how it is checked.
- An external sign-in is identified by issuer and subject and linked by e-mail only after a sign-in, because a matching
  address does not prove the account.
- The client's address is the peer, or comes from `X-Forwarded-For` of your own proxies counted from the right, or anyone
  invents an address or everyone shares one limit.

### Commands and untrusted content

- Everything from outside the process is checked where it enters, type, range, length and format, because it is
  untrusted.
- A value is bound or escaped and never joined into SQL or HTML, and raw output gets a sanitiser, or the value becomes
  code.
- A request with cookies that changes data checks a CSRF token or the `Origin`, never switched off for a test, or another
  site acts as the user.
- Arguments are passed as a list without a shell and after `--`, because a value such as `--output=x` is still an option.
- What content can switch on in the tool that reads it, such as network or local files, is turned off, or the content
  chooses what the tool does.
- Bytes are limited after unpacking and in memory, not only the number of items, because a small file can unpack to a
  huge one.
- A webhook signature is checked over what the provider signs, in constant time, and an old one refused, or it can be
  forged or replayed.
- Formats that can run code while reading, such as `unserialize` or `pickle`, are replaced by data-only formats or
  limited to exact classes.
- Templates written by users get plain values with a limit on time and output, or they can reach into the application.
- HTML and SVG from users go out as attachments or from another domain, because `nosniff` does not stop their scripts.

### Secrets

- Secrets stay out of command arguments, URLs, queues and error texts, because other local users and logs can read them
  there.
- Tokens, cookies, card and personal data and whole bodies are never logged, while sign-in, refusals and changes of
  access are, so that logs tell who did what without holding secrets.
- Tokens come from the secure random source of the language, or they can be guessed.
- A token that is only compared is stored as a hash, without plain copies, so that reading the database gives nothing to
  use.
- A secret that is used again is stored encrypted with a key outside the database, so that a copy of the database does not
  give it away.
- Text is redacted before it is shortened, because a cut token no longer matches the pattern.
- A development shortcut is switched on explicitly, so that a missing setting cannot switch it on.
- A committed or logged secret is revoked and you are told, because removing it does not make it unknown.
- Stored exports and copies of personal data get an end, or they stay for ever.

## Details it reads when needed

Nothing. The skill has no separate files. Details of libraries, such as uploads, URLs from users and password hashing,
stand in the skill for the language, such as [`/toolkit:php`](php.md) or [`/toolkit:java`](java.md).

## What it asks

Nothing of its own. A hole that was there before and a missing cleanup are named in the summary.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes, and a hole that its change opens is closed in
the same change.

## Example

```text
Add a link that lets a customer download an invoice without signing in
```

Claude applies the rules the link touches: the link gets an end, and its token comes from a secure random source and is
stored as a hash.

## Limits

- Only the rules that the change touches are applied.
- It is no scan of a branch. For that there is the built-in `/security-review`.

## Related

- [`/toolkit:side-effects`](side-effects.md) covers webhooks and messages that can happen twice.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md),
  [`toolkit:developer`](../agents/developer.md), [`toolkit:reviewer`](../agents/reviewer.md),
  [`toolkit:security-reviewer`](../agents/security-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) load it for access, input and secrets, as do the
  skills for a language.
- [Which rules apply](../how-it-works/rules.md).
