"""Provider registry: name -> implementation. Business logic asks for a provider by name, never imports a concrete one."""
from app.core.errors import EmailAccountError
from app.mail.providers.base import EmailProvider

PROVIDER_LABELS = {"gmail": "Gmail", "outlook": "Outlook"}


class EmailProviderRegistry:
    def __init__(self) -> None:
        self._providers: dict[str, EmailProvider] = {}

    def register(self, provider: EmailProvider) -> None:
        self._providers[provider.name] = provider

    def get(self, name: str) -> EmailProvider:
        provider = self._providers.get(name)
        if provider is None:
            raise EmailAccountError(f"{PROVIDER_LABELS.get(name, name)} is not supported on this server yet.")
        return provider

    def names(self) -> list[str]:
        return sorted(self._providers)

    def has(self, name: str) -> bool:
        return name in self._providers
