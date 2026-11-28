"""The Module 5 services in one place: one wiring point for the container, the API and the tools."""
from dataclasses import dataclass
from typing import Any

import httpx

from app.mail.providers.registry import EmailProviderRegistry
from app.mail.repositories import ConnectionRepository, CredentialRepository
from app.services.mail.account_service import AccountService
from app.services.mail.token_manager import TokenManager


@dataclass
class MailSuite:
    registry: EmailProviderRegistry
    accounts: AccountService
    tokens: TokenManager
    connections: ConnectionRepository
    credentials: CredentialRepository
    http: httpx.AsyncClient
    # later phases (None until built)
    search: Any = None
    threads: Any = None
    classifier: Any = None
    preferences: Any = None
    priority: Any = None
    actions: Any = None
    drafts: Any = None
    sender: Any = None
    attachments: Any = None
    followups: Any = None
    insights: Any = None
    counts: Any = None
    audit_log: Any = None
