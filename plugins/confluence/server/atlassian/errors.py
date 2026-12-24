class ToolError(Exception):
    """A failure to show to Claude as the result of a tool call. `status` is the HTTP status, or 0."""

    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status
