from __future__ import annotations

from typing import Protocol


class AnalysisGateway(Protocol):
    """Adapter boundary implemented by the persistence/worker integration ticket."""

    def submit(self, payload: dict) -> dict: ...

    def list(self, *, limit: int, offset: int) -> dict: ...

    def get(self, analysis_id: str) -> dict: ...

    def results(self, analysis_id: str) -> dict | tuple[dict, int]: ...

    def delete(self, analysis_id: str) -> dict: ...
