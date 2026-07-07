from typing import Protocol

import pytest

from skip_core.dependencies import DependencyContainer, DependencyNotFoundError


class ExampleProvider(Protocol):
    def get_name(self) -> str: ...


class ExampleProviderImpl(ExampleProvider):
    def get_name(self) -> str:
        return "ExampleProviderImpl"


def test_dependency_container():
    # Wir erstellen einen neuen, leeren DependencyContainer
    container = DependencyContainer()

    # Danach speichern wir unseren ExampleProvider in dem Container.
    # WICHTIG: Der Typ `ExampleProvider` gibt nur das Interface vor. Die Instanz kann beliebig sein,
    # muss eben nur das Protocol (in diesem Fall eben `ExampleProvider`) erfüllen.
    container.bind(ExampleProvider, ExampleProviderImpl())

    # Jetzt überprüfen wir noch, ob unsere Abhängigkeit wirklich im Container gespeichert wurde.
    assert container.require(ExampleProvider)


def test_dependency_container_raises_error_on_duplicate_entry():
    container = DependencyContainer()

    # Wir speichern wieder unsere Abhängigkeit in den Container
    container.bind(ExampleProvider, ExampleProviderImpl())

    # Jetzt schreiben wir die gleiche Abhängigkeit ein zweites Mal in den Container. Da diese immer
    # eindeutig sein müssen, schlägt das fehl.
    with pytest.raises(ValueError):
        container.bind(ExampleProvider, ExampleProviderImpl())


def test_dependency_container_raises_error_on_missing_provider():
    container = DependencyContainer()

    # Eine nicht vorhandene Abhängigkeit löst natürlich auch einen Fehler aus, wenn sie angefragt wird.
    with pytest.raises(DependencyNotFoundError):
        container.require(ExampleProvider)


def test_duplicate_dependency_with_different_names():
    container = DependencyContainer()
    container.bind(ExampleProvider, ExampleProviderImpl())

    # Wir speichern die gleiche Abhängigkeit nochmal unter einem anderen namen. Das sollte gehen, ohne einen Fehler
    # zu erzeugen. Das macht in diesem Fall keinen Sinn, weil es sich um die gleichen Implementierungen handelt, aber
    # man kann später unterschiedliche Varianten für die gleiche Abhängigkeit speichern.
    container.bind(ExampleProviderImpl, ExampleProviderImpl(), name="alternative")
