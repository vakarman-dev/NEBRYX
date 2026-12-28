"""Public values shared between the CLI, Qt and native package adapters."""
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


@dataclass(frozen=True)
class PackageRef:
    id: str
    name: str
    source: str
    scope: str = ""
    installed: str = ""
    candidate: str = ""
    origin: str = ""


@dataclass(frozen=True)
class Change:
    action: str
    package: str
    old: str = ""
    new: str = ""
    requested: bool = False


@dataclass(frozen=True)
class OperationPlan:
    action: str
    backend: str
    argv: tuple[str, ...]
    changes: tuple[Change, ...] = ()
    warnings: tuple[str, ...] = ()
    requires_root: bool = False
    size: int | None = None
    files: tuple[str, ...] = ()
    blocked: str = ""


class Status(StrEnum):
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PARTIAL = "partial"
    UNSUPPORTED = "unsupported"
    NEEDS_CONFIRMATION = "needs_confirmation"


@dataclass(frozen=True)
class OperationResult:
    code: int
    status: Status
    started: str
    finished: str
    log: str


class Provider(Protocol):
    def search(self, term: str, partial: bool = False) -> list[PackageRef]: ...
    def info(self, name: str) -> PackageRef: ...
    def list(self) -> list[PackageRef]: ...
    def plan_install(self, name: str) -> OperationPlan: ...
    def plan_remove(self, name: str) -> OperationPlan: ...
    def plan_update(self) -> OperationPlan: ...
    def clean(self) -> OperationPlan: ...
    def check(self) -> dict[str, str]: ...
