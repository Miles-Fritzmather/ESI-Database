"""Caves database: no scrapers or site-name registry configured yet.

Add extractor specs and a FILE_MAP here (mirroring extractors/watersheds/__init__.py) as
cave data files arrive in inputs/Caves/, plus a REGISTRY_PATH if a cave site registry is
provided.
"""

EXTRACTORS: dict = {}
FILE_MAP: dict[str, str] = {}
REGISTRY_PATH = None
