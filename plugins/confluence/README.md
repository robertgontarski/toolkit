# confluence

Read and update pages in Confluence Server and Confluence Data Center from Claude Code. Confluence Cloud is not
supported.

Claude can read and search pages, and after you allow each change it can create, update and comment on them. It cannot
delete or move pages, change permissions or upload files.

## Installation

```
/plugin marketplace add robertgontarski/toolkit
/plugin install toolkit-confluence@robertgontarski
```

Its skill is `/toolkit-confluence:pages`. It works without the `toolkit` plugin.

## Requirements

- Python 3.9 or newer as `python3`. Nothing else is installed.
- Confluence 7.9 or newer for a personal access token. Older versions work with a user name and password.

## Configuration

Create a token in Confluence under **Profile > Settings > Personal Access Tokens**. A token from Jira does not work
here. Then use one of these. The first complete one wins, and they are never mixed.

1. Environment variables: `CONFLUENCE_BASE_URL` and `CONFLUENCE_PAT`.
2. The options of the plugin: `/plugin configure toolkit-confluence@robertgontarski`. Claude Code keeps the token in its
   credential store.
3. The file `~/.claude/confluence.env`, which only you should be able to read (`chmod 600`):

   ```bash
   CONFLUENCE_BASE_URL="https://confluence.example.com"
   CONFLUENCE_PAT="your token"
   ```

If your Confluence lives under a path, such as `https://example.com/wiki`, include it in the address.

| Variable | Meaning |
| --- | --- |
| `CONFLUENCE_USER`, `CONFLUENCE_PASS` | User name and password, instead of `CONFLUENCE_PAT` |
| `CONFLUENCE_CA_BUNDLE` | PEM file of an internal certificate authority |
| `CONFLUENCE_ALLOW_HTTP=1` | Accept an `http://` address, which sends the token unencrypted |

To check it, ask Claude "who am I in Confluence?".

### Reading without questions

Claude Code asks before it uses a tool for the first time. To allow the reads, add this to `~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "mcp__plugin_toolkit-confluence_confluence__get_page",
      "mcp__plugin_toolkit-confluence_confluence__get_page_by_title",
      "mcp__plugin_toolkit-confluence_confluence__search",
      "mcp__plugin_toolkit-confluence_confluence__whoami"
    ]
  }
}
```

Tools that change something ask every time, whatever the rules say.

## How pages are changed

Confluence saves a page in its storage format, which holds more than Markdown can: macros, mentions, layouts, merged
table cells. So there are two ways to update a page:

- **Edits** replace exact parts of the storage format and leave everything else untouched. Claude should use them for
  an existing page.
- **A new body**, usually written in Markdown, replaces the whole text. The preview refuses it when macros or other
  content would disappear, unless you accept that, and warns about formatting that would be lost.

Both need a preview first. The write is refused when it differs from its preview or when the page changed after it.

In Markdown, `> [!INFO] Title` starts an info panel, and `NOTE`, `TIP` and `WARNING` work the same way. A code block in
a language that only newer versions of Confluence highlight, such as Go or JSON, is saved as plain text.

## Security

- The token is sent only to the configured address. The server follows no redirects and always verifies certificates.
- Whatever Claude reads from a page becomes part of the conversation with the model.
