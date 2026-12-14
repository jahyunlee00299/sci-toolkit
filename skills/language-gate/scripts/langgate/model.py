"""Finding model shared by every detector."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

CRITICAL = "CRITICAL"
WARNING = "WARNING"
INFO = "INFO"
SEVERITY_ORDER = {CRITICAL: 0, WARNING: 1, INFO: 2}


@dataclass
class Finding:
    """One language finding at a character span of one line.

    ``fix`` is the replacement for ``token`` and is set only when the detector knows the
    correction. ``certain`` marks a fix that `fix --apply` may write without review: a
    non-word with exactly one standard spelling, outside any protected span.
    """
    category: str                 # foreign-script, accent, latin-foreign, en-british, ...
    severity: str
    line: int                     # 1-based
    col: int                      # 0-based char offset in the line
    token: str
    message: str
    rule: str = ""
    fix: str | None = None
    certain: bool = False
    path: str = ""
    protected: bool = False       # inside quotes / citation line: report, never auto-fix
    extra: dict = field(default_factory=dict)

    @property
    def end(self) -> int:
        return self.col + len(self.token)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["end"] = self.end
        return d
