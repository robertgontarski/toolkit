# jira

Read and update issues in Jira Server and Jira Data Center from Claude Code. Jira Cloud is not supported.

Claude can read and search issues, and after you allow each change it can create, edit, assign and comment on them,
change their status, move them to a sprint and log your time. It cannot delete anything.

## Installation

```
/plugin marketplace add robertgontarski/toolkit
/plugin install jira@robertgontarski
```

Its skill is `/toolkit:jira`, with the prefix that all plugins of this marketplace share. It works without the
`toolkit` plugin.

## Requirements

- Python 3.9 or newer as `python3`. Nothing else is installed.
- Jira 8.14 or newer for a personal access token. Older versions work with a user name and password. Creating issues
  needs Jira 8.4 or newer.

## Configuration

Create a token in Jira under **Profile > Personal Access Tokens**. Then use one of these. The first complete one wins,
and they are never mixed.

1. Environment variables: `JIRA_BASE_URL` and `JIRA_PAT`.
2. The options of the plugin: `/plugin configure jira@robertgontarski`. Claude Code keeps the token in its credential
   store.
3. The file `~/.claude/jira.env`, which only you should be able to read (`chmod 600`):

   ```bash
   JIRA_BASE_URL="https://jira.example.com"
   JIRA_PAT="your token"
   ```

| Variable | Meaning |
| --- | --- |
| `JIRA_USER`, `JIRA_PASS` | User name and password, instead of `JIRA_PAT` |
| `JIRA_CA_BUNDLE` | PEM file of an internal certificate authority |
| `JIRA_ALLOW_HTTP=1` | Accept an `http://` address, which sends the token unencrypted |

To check it, ask Claude "who am I in Jira?".

### Default values for new issues

`~/.claude/jira-defaults.json` is optional. It fills fields you would otherwise repeat for every new issue, by project
and field name. The preview marks the values that came from it.

```json
{
  "PROJ": {
    "Components": ["API"],
    "Labels": ["backend"]
  }
}
```

### Reading without questions

Claude Code asks before it uses a tool for the first time. To allow the most common reads, add this to
`~/.claude/settings.json`:

```json
{
  "permissions": {
    "allow": [
      "mcp__plugin_toolkit_jira__get_issue",
      "mcp__plugin_toolkit_jira__search",
      "mcp__plugin_toolkit_jira__whoami"
    ]
  }
}
```

Tools that change something ask every time, whatever the rules say.

## Security

- The token is sent only to the configured address. The server follows no redirects and always verifies certificates.
- Whatever Claude reads from an issue becomes part of the conversation with the model.
