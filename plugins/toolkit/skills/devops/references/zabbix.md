# Zabbix

This is about templates, items, triggers and the agent, not about running the server. The current version with long
support is 8.0, and 7.0 is still in use. Look which one the project has: an export names it in `version`. No tool checks
an export without a server, so say that it was not imported.

## Templates in the repository

- **Items and triggers belong into a template**, not on a host. What differs between hosts is a user macro with a
  default in the template: `{$HTTP.ERRORS.MAX}`. A value on the host beats the template, the template beats the global
  one. A context, `{$DISK.MAX:"/var"}`, sets one value for one object.
- Export as YAML and commit that. **Keep every `uuid`**: the import finds existing elements by it, and a changed one
  makes a new item without its history. A new element gets a new UUID of version 4 without hyphens, never a copied one.
- The option "Delete missing" of an import removes everything that is not in the file, with its history, and macros too.
  Name that before the user imports.
- A secret macro cannot be read back and does not belong into a file. Name the ones that have to be filled in after the
  import, or use a vault. Its value can still show when an item sends it somewhere, so do not put it into a key.

## Collecting

- Passive: the server asks the agent, which answers only addresses in `Server`. Active: the agent asks for its list and
  sends, with `ServerActive`. **Then `Hostname` has to be the name of the host in Zabbix, upper and lower case
  included**, or nothing arrives. Behind a NAT take active.
- **Ask once, take apart many times**: one master item fetches the JSON, dependent items take their value by JSONPath.
  That goes three levels deep. The master item itself needs no history.
- Steps of preprocessing run in their order. Say for each what happens on failure: an error text stored as 0 looks like
  a healthy value.
- "Discard unchanged" stores nothing, so no trigger is evaluated and `nodata()` fires. Take "Discard unchanged with
  heartbeat", with a heartbeat clearly shorter than the time of `nodata()`.
- A counter gets "Change per second".

## Triggers

- **`last()` alone flaps.** Use `min`, `avg` or `count` over a time, and another condition for the recovery:

  ```
  problem:   min(/App by HTTP/app.queue.size,10m)>{$QUEUE.MAX}
  recovery:  max(/App by HTTP/app.queue.size,10m)<{$QUEUE.OK}
  ```

- An item that no longer sends leaves its trigger as it was. Have one `nodata()` for each source, not for each item. Its
  time is at least 30 seconds, and several intervals of the item. When a proxy was away it waits, unless the third
  parameter is `"strict"`.
- **Dependencies keep one cause from sending a hundred messages**: "no answer from the application" depends on "host not
  reachable". A trigger of a template can depend on one of another template or a host. A trigger of a host cannot depend
  on one of a template.
- A secret macro does not work in a trigger. Give a trigger a severity, a description that says what to do, and tags by
  which actions choose.

## Discovery

- Filter in the rule, with macros, so that a host can change it: no temporary file systems, no virtual interfaces.
- **"Delete lost resources: Immediately" deletes the history as soon as a filter is wrong.** Let the rule disable them
  soon and delete them later. In an export these are `enabled_lifetime` and `lifetime`.
- The key of a prototype holds the macro, `vfs.fs.size[{#FSNAME},pused]`, or only one item is created.

## Storage

History is kept for 31 days and trends for 365, unless set. Every item with a short interval multiplies that. Trends
exist only for numbers. A global setting of the housekeeper can override what stands in the template: name it when the
period matters.

## Commands on the host

- `UserParameter=key[*],command $1` runs on the monitored host with the rights of the agent. Leave
  `UnsafeUserParameters=0`: it refuses quotes, `;`, `|`, `$` and others in the values. Do not give the agent `sudo` for
  everything, but for the exact command.
- A command has to end within `Timeout`, 3 seconds unless set. A slow one goes into a schedule that writes a file, and
  the agent reads the file.
- `system.run` is denied by default. Do not allow it as a whole. In `AllowKey` and `DenyKey` the first line that matches
  wins, so an exception stands before the rule.

## Encryption

Without `TLSConnect` and `TLSAccept` everything goes over the network in plain text. With a pre-shared key:
`TLSConnect=psk` for active, `TLSAccept=psk` for passive checks, one key for each host with an identity of its own. The
identity is not secret and is sent in plain text. The key file is readable only for the user of the agent and never
committed. The same setting is needed on the server for that host, at the same time, or the host is lost: say so in the
order of the steps.
