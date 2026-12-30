class ToolError(Exception):
    """A failure to show to Claude as the result of a tool call. `status` is the HTTP status, or 0.

    `said` is what a model server wrote about it. It can quote what was sent or answered, so `plain` is without it.
    """

    def __init__(self, message, status=0, said=""):
        super().__init__(message + said)
        self.plain = message
        self.status = status
