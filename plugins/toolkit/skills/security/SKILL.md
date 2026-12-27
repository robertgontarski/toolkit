---
name: security
description: Rules for writing code that decides who may do what, or that handles secrets and untrusted content, in any programming language - endpoints for users' data, sign-in, sessions, roles, invitations, tokens, share and reset links, personal data, webhooks, exports and downloads, templates written by users, shell commands. Use when writing or changing such code, and as a checklist when reviewing it. Not for scanning a whole branch for vulnerabilities, that is what /security-review does.
---

# Security: access, accounts, secrets, untrusted content

Apply the rules the change touches, and no others. The skill for the language has the details of its libraries, such
as uploads, URLs from users and password hashing. When reviewing, report who sends what and what they get.

**A hole that your change opens is closed in the same change**, not listed as an open point: a new link needs an end,
a new way to write without an account needs a limit. A hole that was there before goes into the summary. Close it with
the smallest thing that works, without new settings, filters or modules nobody asked for.

## Who may do what

- **Put the owner or tenant into the query itself**, `WHERE id = ? AND team_id = ?`, on every path to the object:
  lists, counts, search, exports, downloads, and every id in a body or in a URL such as `/teams/1/files/2`.
- **Test each new path as a user of another tenant**, and as one with too low a role. Someone else's object answers
  exactly like a missing one.
- **A rule about a record covers its parts.** If a paid invoice cannot change, neither can its lines and attachment.
- **Moving or merging data changes who sees it.** Check who already has access to the target, shared links included.
- **What is granted can be withdrawn**: a member, a token, a share, a stored credential. Decide what
  happens to the links and tokens a person made when that person loses access.
- **A queued export checks the right again when it runs**, and so does its download.
- List the fields a client may set. Owner, role, price and status are not among them.
- Nobody grants, changes or removes a role above their own. Check "the last admin stays" under a lock that all such
  changes take, or two admins can remove each other. Below `SERIALIZABLE` a transaction alone does not prevent it.
- An e-mail address used to sign in changes only after the new address confirms it, and the old one is told.
- A cache of personal data has the user or tenant in its key, and the response says `Cache-Control: private` or
  `no-store`. A cookie alone does not keep a shared cache from storing it.

## Accounts and sessions

- Issue a new session id at sign-in and after a second factor. End the other sessions, half-finished sign-ins and open
  reset links when the password changes **and when a second factor is switched on**. After a reset end access tokens too.
- Creating a long-lived token, or changing how one signs in, needs a fresh sign-in, for example the password again.
- The password can change while a slow check runs. Before you create the session, lock the account row and compare the
  stored hash again. Rehash only after that.
- **Count an attempt before you check the secret**, in one conditional statement, or parallel requests pass the limit.
  Success clears the count of that account, not of the client. A newly sent code clears nothing.
- **For every limit ask who can fill it and who is then shut out.** An attempt refused by the limit per client must not
  count towards the limit per account, or one stranger locks the owner out. A successful reset clears the counters for
  passwords and reset mails. It clears the one for second-factor codes only if those codes go to the same mailbox.
- Use up a one-time token with a conditional update in the transaction of the action, so that a rejected new password
  does not waste it. Opening the link with GET changes nothing, because mail scanners open links too. Build the link
  from a configured base URL, not from the `Host` header.
- For a signed token the verifier fixes the algorithm and the trusted keys. `kid` only picks one of them. Check issuer,
  audience and expiry too.
- Identify an external sign-in by issuer and subject. If its e-mail matches an existing account, link them only after a
  sign-in to that account.
- The client's address is the peer of the connection. Only behind your own proxies take it from `X-Forwarded-For`,
  counted from the right, and check that the application server passes the header on, or everyone shares one limit.

## Commands and untrusted content

- **Everything from outside the process is untrusted**: requests, messages, files, answers of other services. Check
  type, range, length and format where it enters, against what is allowed.
- A value from outside never becomes part of SQL or HTML by joining text: bind it, or escape it for the place it goes
  to. Raw output such as `|raw`, `{!! !!}`, `v-html` or `dangerouslySetInnerHTML` needs a sanitiser.
- A form or endpoint with cookies that changes data checks a CSRF token or the `Origin`. Never switch a protection off
  to make a test pass.
- Pass arguments as a list, without a shell. A value such as `--output=x` is still an option: put `--` before it, or
  `--end-of-options` before a git revision (`rev-parse` also needs `--verify`). Refuse a leading `-` if the tool knows
  neither. Allow only known forms of the value: curl reads the file named in `@file`.
- Turn off what the content can switch on in the tool that reads it: helper programs, network, local files.
- **Limit the bytes after unpacking**, and the bytes of every output you keep in memory, not only the number of items.
- Verify a webhook signature over exactly what the provider signs, mostly the raw bytes before parsing, and compare in
  constant time. Refuse an old signed timestamp.
- `unserialize`, `pickle` and `ObjectInputStream` can run code while reading. Use a format that holds only data. If the
  format is fixed and you cannot avoid it, allow only the exact classes you expect.
- Templates written by users get plain values, never objects of the application, with a limit on time and output.
- HTML and SVG from users go out as attachments or from another domain. `nosniff` does not stop their scripts.

## Secrets

- Keep secrets out of command arguments, which other local users can read, and out of URLs (except one-time and share
  links), queues and error texts. Pass them to a tool through standard input or a protected file. A queued mail job
  creates its token when it runs.
- Never log tokens, cookies, card data, personal data or a whole request or response body: log ids and chosen fields. Do
  log sign-in, refusal and every change of password, role or second factor, with who did it.
- Make tokens with the secure random source of the language.
- Store a token that is only compared, such as one for a reset link or an API, as a hash. Then look for copies of the
  plain one: a saved return address, a log line, a job.
- Store a secret that has to be used again, such as a password for another service, encrypted with a key kept outside of
  the database, never in plain text in a row.
- Redact before you shorten a text. A cut token no longer matches the pattern.
- New development shortcuts, such as printing mail to the console, are switched on explicitly. A missing setting must not
  switch them on.
- A secret that was committed or logged has to be revoked, not only removed. Tell the user.
- Stored exports and copies of personal data need an end. If the project has no cleanup, propose one in the summary.
