"""Optional password access for a deployment behind HTTPS."""

from collections.abc import Callable
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials


def require_password(password: str) -> Callable[..., None]:
    """Build a browser-compatible access check with a public health probe."""
    if not password or not password.isascii():
        raise ValueError("Web access password must be nonempty ASCII")
    basic = HTTPBasic(auto_error=False)
    expected = password.encode("ascii")

    def authenticate(
        request: Request,
        credentials: Annotated[HTTPBasicCredentials | None, Depends(basic)],
    ) -> None:
        if request.scope["route"].path == "/healthz":
            return
        if (
            credentials is not None
            and credentials.username == "quant"
            and compare_digest(credentials.password.encode("utf-8"), expected)
        ):
            return
        raise HTTPException(
            status_code=401,
            detail="Authentication required",
            headers={"WWW-Authenticate": 'Basic realm="Quant Analyst"'},
        )

    return authenticate
