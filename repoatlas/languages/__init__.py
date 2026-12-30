"""Internal language extension contract."""
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from ..ir import Diagnostic, Resolution, SourceFile, Syntax


class Resolver(Protocol):
    def resolve(self, file: SourceFile) -> Resolution: ...


@dataclass(frozen=True, slots=True)
class Analyzer:
    language: str
    suffixes: tuple[str, ...]
    capabilities: frozenset[str]
    parse: Callable[[str, str], Syntax]
    resolver: Callable[[Mapping[str, SourceFile], list[Diagnostic]], Resolver]
    module: Callable[[str], str] = str
    decode: Callable[[bytes], str] = lambda raw: raw.decode("utf-8-sig")


def registry(analyzers: tuple[Analyzer, ...]) -> dict[str, Analyzer]:
    result = {}
    for analyzer in analyzers:
        for suffix in analyzer.suffixes:
            if suffix.lower() in result:
                raise ValueError(f"Duplicate extension: {suffix}")
            result[suffix.lower()] = analyzer
    return result
