"""Image provider contract. A provider only submits, polls and reports balance;
credit gating, storage and asset registration stay with the control plane."""
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path


class ProviderError(Exception):
    pass


@dataclass
class ImageRequest:
    model: str
    prompt: str
    ratio: str
    resolution: str
    count: int
    references: list = field(default_factory=list)


@dataclass
class PollResult:
    status: str
    files: list = field(default_factory=list)
    error: str = ''

    @property
    def done(self):
        return self.status != 'running'


class ImageProvider:
    name = ''

    def balance(self):
        """Current credit balance as Decimal, or None when the provider cannot tell."""
        raise NotImplementedError

    def submit(self, request: ImageRequest) -> dict:
        """Starts one generation and returns a JSON-serialisable handle for poll()."""
        raise NotImplementedError

    def poll(self, handle: dict, download_dir: Path) -> PollResult:
        raise NotImplementedError


def load(name, settings):
    if name == 'xyq':
        from providers.xyq import XyqProvider
        return XyqProvider(settings)
    raise ProviderError('unknown image provider: ' + name)


__all__ = ['Decimal', 'ImageProvider', 'ImageRequest', 'PollResult', 'ProviderError', 'load']
