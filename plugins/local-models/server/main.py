#!/usr/bin/env python3
"""MCP server that hands work to a model on the user's own computer or network. Needs only Python 3.9 or newer."""

import argparse
import functools
import json
import os
from pathlib import Path

from models import config
from models.mcp import Server
from models.tools import INSTRUCTIONS, TOOLS

MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin/plugin.json"


def create_server(arguments=None):
    """The server with the options of the plugin. All but the key come as arguments, which other users of the machine
    can read."""
    version = json.loads(MANIFEST.read_text(encoding="utf-8"))["version"]
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for option in ("--base-url", "--model", "--context", "--allow-http"):
        parser.add_argument(option)
    options = vars(parser.parse_args(arguments))
    options["api_key"] = os.environ.get("MODELS_OPTION_API_KEY")
    project = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    return Server("models", version, INSTRUCTIONS, TOOLS, functools.partial(config.load, options, project))


if __name__ == "__main__":
    create_server().run()
