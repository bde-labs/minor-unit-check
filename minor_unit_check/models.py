from dataclasses import dataclass, asdict
from typing import Any


class InputError(ValueError):
    """Input cannot be checked safely."""


@dataclass(frozen=True)
class Finding:
    file: str
    id: str
    check: str
    severity: str
    expected: str
    stated: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)
