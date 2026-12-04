"""Ablage der Template-Quellen.

Das Interface kapselt die Persistenz; die In-Memory-Variante kann spaeter
gegen eine Datenbank-Implementierung getauscht werden.
"""

from abc import ABC, abstractmethod
from collections.abc import Sequence
from threading import Lock

from .errors import TemplateSourceAlreadyExistsError, TemplateSourceNotFoundError
from .sources import GitHubSourceSpec, LocalSourceSpec

SourceSpec = LocalSourceSpec | GitHubSourceSpec


class TemplateSourceRepository(ABC):

    @abstractmethod
    def list(self) -> list[SourceSpec]:
        """Alle Quellen in Prioritaetsreihenfolge (erste gewinnt)."""
        raise NotImplementedError

    @abstractmethod
    def get(self, name: str) -> SourceSpec:
        raise NotImplementedError

    @abstractmethod
    def add(self, spec: SourceSpec) -> SourceSpec:
        raise NotImplementedError

    @abstractmethod
    def update(self, name: str, spec: SourceSpec) -> SourceSpec:
        raise NotImplementedError

    @abstractmethod
    def delete(self, name: str) -> None:
        raise NotImplementedError


class InMemoryTemplateSourceRepository(TemplateSourceRepository):

    def __init__(self, initial: Sequence[SourceSpec] = ()) -> None:
        self._lock = Lock()
        self._sources: dict[str, SourceSpec] = {}
        for spec in initial:
            self.add(spec)

    def list(self) -> list[SourceSpec]:
        with self._lock:
            return list(self._sources.values())

    def get(self, name: str) -> SourceSpec:
        with self._lock:
            try:
                return self._sources[name]
            except KeyError:
                raise TemplateSourceNotFoundError(name) from None

    def add(self, spec: SourceSpec) -> SourceSpec:
        with self._lock:
            if spec.name in self._sources:
                raise TemplateSourceAlreadyExistsError(spec.name)
            self._sources[spec.name] = spec
            return spec

    def update(self, name: str, spec: SourceSpec) -> SourceSpec:
        with self._lock:
            if name not in self._sources:
                raise TemplateSourceNotFoundError(name)
            if spec.name != name and spec.name in self._sources:
                raise TemplateSourceAlreadyExistsError(spec.name)
            # Position beibehalten, auch bei Umbenennung
            self._sources = {
                (spec.name if key == name else key): (spec if key == name else value)
                for key, value in self._sources.items()
            }
            return spec

    def delete(self, name: str) -> None:
        with self._lock:
            if self._sources.pop(name, None) is None:
                raise TemplateSourceNotFoundError(name)
