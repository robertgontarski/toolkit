#!/usr/bin/env python3
"""MCP server for Confluence Server and Data Center (REST API v1). Needs only Python 3.9 or newer."""

import json
from pathlib import Path

from atlassian import config
from atlassian.mcp import Server
from atlassian.rest import Client
from confluence.tools import INSTRUCTIONS, TOOLS

MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin/plugin.json"


def create_server():
    version = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
    return Server("confluence", version, INSTRUCTIONS, TOOLS, lambda: Client(config.load("confluence")))


if __name__ == "__main__":
    create_server().run()
