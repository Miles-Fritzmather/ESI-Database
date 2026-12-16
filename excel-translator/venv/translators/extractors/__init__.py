"""Multi-database extractor registry.

Each child folder of ``inputs/`` is its own database. A :class:`DatabaseSpec` bundles that
database's extractor specs, the input-file -> extractor mapping, and an optional site-name
registry workbook. :data:`EXTRACTORS` is a flattened union of every database's specs, kept
for backward compatibility with callers that look up an extractor by key alone
(e.g. ``sql_injector.load_extractor_spec``).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from sql_injector import ExtractorSpec  # type: ignore[import-not-found]

from . import caves, watersheds


@dataclass(frozen=True)
class DatabaseSpec:
    name: str                              # input folder name, e.g. "Watersheds"
    extractors: dict[str, ExtractorSpec]
    file_map: dict[str, str]               # input filename -> extractor key
    registry_path: Optional[Path] = None   # site-name registry workbook, if any
    # Extractor keys whose files are recognized but deliberately NOT injected (kept in code,
    # excluded from builds because their entries can't be made complete yet).
    excluded_keys: frozenset = field(default_factory=frozenset)
    # Extra (conn, input_dir) build steps run after registry seeding and before injection,
    # e.g. seeding non-registry site sets or writing standalone side tables.
    extra_builders: tuple[Callable, ...] = ()


DATABASES: dict[str, DatabaseSpec] = {
    "Watersheds": DatabaseSpec(
        name="Watersheds",
        extractors=watersheds.EXTRACTORS,
        file_map=watersheds.FILE_MAP,
        registry_path=watersheds.REGISTRY_PATH,
        excluded_keys=watersheds.EXCLUDED_KEYS,
        extra_builders=watersheds.EXTRA_BUILDERS,
    ),
    "Caves": DatabaseSpec(
        name="Caves",
        extractors=caves.EXTRACTORS,
        file_map=caves.FILE_MAP,
        registry_path=caves.REGISTRY_PATH,
    ),
}


# Flattened union of all databases' extractors (backward-compatible lookup by key).
EXTRACTORS: dict[str, ExtractorSpec] = {}
for _db in DATABASES.values():
    EXTRACTORS.update(_db.extractors)
