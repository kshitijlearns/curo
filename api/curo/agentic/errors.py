from __future__ import annotations


class WorkflowError(Exception):
    """A refused step, with a message written for the agent (or the creator) to act on."""

    def __init__(self, status: int, code: str, message: str, **detail):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.detail = detail

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, **self.detail}


def not_found(what: str) -> WorkflowError:
    return WorkflowError(404, "not_found", f"{what} not found")
