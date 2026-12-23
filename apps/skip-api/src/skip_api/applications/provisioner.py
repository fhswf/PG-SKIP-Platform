import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Protocol

import yaml

from .models import AppInstance, release_name


class ApplicationProvisioner(Protocol):

    async def provision(
        self,
        application: AppInstance,
    ) -> None: ...

    async def deprovision(
        self,
        application: AppInstance,
    ) -> None: ...


class ProvisioningError(Exception):
    pass


class HelmApplicationProvisioner(ApplicationProvisioner):

    def __init__(
        self,
        charts_directory: Path,
        namespace: str,
    ):
        self.charts_directory = charts_directory.resolve()
        self.namespace = namespace

    def _release_name(self, application: AppInstance) -> str:
        return release_name(application)

    def _build_values(self, application: AppInstance) -> dict:

        plan = application.plan

        return {
            # Fuer Claims der Charts, z. B. http-exposure (<name>.apps.<domain>)
            "application": {
                "id": application.id.hex,
                "name": application.name,
            },
            "configuration": plan.configuration,
            "capabilities": {
                name: capability.model_dump()
                for name, capability in plan.capabilities.items()
            },
        }

    async def deprovision(self, application: AppInstance) -> None:

        await self._execute(
            "helm",
            "uninstall",
            self._release_name(application),
            "--namespace",
            self.namespace,
            "--ignore-not-found",
            "--cascade",
            "foreground",
            "--wait",
        )

    async def provision(self, application: AppInstance) -> None:

        chart = application.plan.chart
        chart_path = (self.charts_directory / chart.name).resolve()

        if chart_path.parent != self.charts_directory:
            raise ProvisioningError("Invalid chart path")

        if not (chart_path / "Chart.yaml").is_file():
            raise ProvisioningError("Chart not found")

        metadata = yaml.safe_load(
            (chart_path / "Chart.yaml").read_text()
        )

        if str(metadata["version"]) != chart.version:
            raise ProvisioningError("Chart version mismatch")

        with TemporaryDirectory() as directory:
            values_path = Path(directory) / "values.yaml"

            values_path.write_text(
                yaml.safe_dump(self._build_values(application))
            )

            await self._execute(
                "helm",
                "upgrade",
                "--install",
                self._release_name(application),
                str(chart_path),
                "--namespace",
                self.namespace,
                "--values",
                str(values_path),
            )

    async def _execute(self, *args: str) -> None:

        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            _, stderr = await process.communicate()

        except OSError as error:
            raise ProvisioningError(
                f"Could not execute Helm: {error}"
            ) from error

        if process.returncode != 0:
            message = stderr.decode(errors="replace").strip()

            raise ProvisioningError(
                f"Helm failed with exit code {process.returncode}"
                + (f": {message}" if message else "")
            )
