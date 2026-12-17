"""Emit only a structurally validated public version snapshot to the Vite build."""
from pathlib import Path
import sys

sys.path.append(str(Path(__file__).resolve().parent))
import catalog_guard as guard


def build(root):
    for name in ("src", "src/data", guard.CATALOG, guard.VERSIONS):
        guard.regular(root / name)
    path = root / guard.VERSIONS
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("invalid version input")
    files = {guard.CATALOG: (root / guard.CATALOG).read_bytes(), guard.VERSIONS: path.read_bytes()}
    # Use the same closed schema and cross-car checks as the trusted comparator.
    # This local build is not a substitute for review or CI authorization.
    snapshot = guard.snapshot(files, None)
    return guard.encoded(snapshot["versions"]["catalog"])


if __name__ == "__main__":
    try:
        sys.stdout.buffer.write(build(Path(__file__).resolve().parents[1]))
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        sys.exit("Invalid public version snapshot. Check the catalog and version bindings.")
