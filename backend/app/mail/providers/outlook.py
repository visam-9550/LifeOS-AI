"""Outlook / Microsoft Graph adapter: DECLARED, NOT IMPLEMENTED.

This file marks where a second provider plugs in. To add Outlook, subclass `EmailProvider` here (Microsoft identity platform OAuth
with PKCE, then Graph `/me/messages`, `/me/mailFolders`, `/me/sendMail`), register it in `EmailProviderRegistry`, and add its scopes
to the OAuth service. Nothing in the services or tools needs to change, because they only use the provider-independent contract.
"""
from app.mail.providers.base import EmailProvider

OUTLOOK_SCOPES = ("offline_access", "User.Read", "Mail.Read", "Mail.ReadWrite", "Mail.Send")  # what an implementation would request


class OutlookProvider(EmailProvider):  # pragma: no cover - intentionally unimplemented
    name = "outlook"

    def __init__(self) -> None:
        raise NotImplementedError("The Outlook adapter is not implemented. See this module's docstring for how to add it.")
