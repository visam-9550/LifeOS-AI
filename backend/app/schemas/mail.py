"""Email API shapes: accounts, search, messages, threads. Credentials never appear in any of these."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


# ---------------------------------------------------------------- accounts
class AccountOut(BaseModel):
    id: str
    provider: str
    email: str
    name: str | None = None
    status: str  # active | needs_reauth
    access: str  # read | read_write
    capabilities: list[str] = []
    needs_reauth: bool = False
    connected_at: datetime | None = None
    last_used_at: datetime | None = None
    last_error: str | None = None


class AccountListOut(BaseModel):
    items: list[AccountOut]
    configured: bool = Field(description="False when the server has no Google OAuth client: connecting is impossible until it is set up")
    providers: list[str] = []
    max_accounts: int = 3


class AuthorizeOut(BaseModel):
    authorization_url: str
    note: str = "Open this address to sign in with Google. Only the permissions listed there are requested."
