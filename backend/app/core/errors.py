from fastapi import HTTPException


class AppError(HTTPException):
    """An error with a stable machine-readable code for the frontend."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(status, detail={"code": code, "message": message})


def not_found(what: str = "Record") -> AppError:
    return AppError(404, "not_found", f"{what} not found.")


def forbidden(message: str = "You do not have permission to do this.") -> AppError:
    return AppError(403, "forbidden", message)


def conflict(message: str) -> AppError:
    return AppError(409, "conflict", message)
