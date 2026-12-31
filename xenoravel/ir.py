"""Internal records. Line numbers are one-based within the owning file."""
from dataclasses import dataclass, field


@dataclass(slots=True, frozen=True)
class Symbol:
    name: str
    qualified: str
    kind: str
    line: int
    end_line: int | None = None
    complexity: int | None = None
    column: int | None = None
    end_column: int | None = None


@dataclass(slots=True, frozen=True)
class ImportRef:
    module: str
    kind: str
    line: int
    type_only: bool = False
    name: str | None = None
    alias: str | None = None
    level: int = 0
    global_scope: bool = True
    column: int | None = field(default=None, compare=False)
    end_line: int | None = field(default=None, compare=False)
    end_column: int | None = field(default=None, compare=False)
    mixed: bool = False


@dataclass(slots=True, frozen=True)
class Call:
    caller: str
    name: str
    line: int


@dataclass(slots=True)
class Syntax:
    symbols: list[Symbol] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)
    parser: str | None = None
    fallback: str | None = None
    issues: list[str] = field(default_factory=list)
    tree: object | None = field(default=None, repr=False, compare=False)
    package_names: dict[str, bool] = field(default_factory=dict)
    prior_package_names: dict[tuple[int, str], bool] = field(default_factory=dict)


@dataclass(slots=True)
class SourceFile:
    path: str
    language: str
    module: str
    lines: int = 0
    syntax: Syntax = field(default_factory=Syntax)
    error: str | None = None


@dataclass(slots=True, frozen=True)
class Diagnostic:
    path: str
    message: str
    line: int | None = None


@dataclass(slots=True, frozen=True)
class Dependency:
    source: str
    target: str
    ref: ImportRef
    ambiguous: bool = False


@dataclass(slots=True, frozen=True)
class Missing:
    ref: ImportRef
    spelling: str
    external: bool = False


@dataclass(slots=True, frozen=True)
class Target:
    file: str
    symbol: str


@dataclass(slots=True)
class Resolution:
    dependencies: list[Dependency] = field(default_factory=list)
    missing: list[Missing] = field(default_factory=list)
    targets: dict[Call, Target] = field(default_factory=dict)
