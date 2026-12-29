"""Export the real FastAPI OpenAPI schema to ``backend/openapi.json``.

Usage (from the repository root): ``python -m backend.export_openapi [--check]``

The schema comes from :func:`backend.main.create_app` (no lifespan, no database, no network)
and is serialized deterministically (sorted keys, 2-space indent, trailing newline).
``--check`` exits 1 when the committed file differs from the current application.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .core.config import Settings
from .main import create_app

__all__ = ["OPENAPI_PATH", "build_openapi", "render_openapi", "main"]

OPENAPI_PATH = Path(__file__).resolve().parent / "openapi.json"


def build_openapi() -> dict[str, Any]:
    # Settings without .env/environment: the schema must not depend on local configuration.
    app = create_app(settings=Settings(_env_file=None, gemini_api_key=""))  # type: ignore[call-arg]
    return app.openapi()


def render_openapi(schema: dict[str, Any] | None = None) -> str:
    return (
        json.dumps(schema or build_openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="verify instead of writing")
    parser.add_argument("--output", type=Path, default=OPENAPI_PATH)
    args = parser.parse_args(argv)
    text = render_openapi()
    json.loads(text)  # must be valid JSON
    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.is_file() else ""
        if current != text:
            print(f"{args.output} is out of date; run python -m backend.export_openapi")
            return 1
        print(f"{args.output} is up to date")
        return 0
    tmp = args.output.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(args.output)
    paths = json.loads(text)["paths"]
    print(f"wrote {args.output} ({len(paths)} paths)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
