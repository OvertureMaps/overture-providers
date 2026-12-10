"""The interface every division boundary source implements."""

from __future__ import annotations

from abc import ABC, abstractmethod


class DivisionSource(ABC):
    """A division boundary dataset with a current download URL and version.

    The URL and version are separate calls so callers can resolve them as
    separate steps. Some URLs are short-lived; resolve them as late as possible.
    """

    @abstractmethod
    def resolve_url(self) -> str:
        """Return the URL to download the current boundary file from."""

    @abstractmethod
    def resolve_version(self) -> str:
        """Return the current version as a nodash ``YYYYMMDD`` string."""
