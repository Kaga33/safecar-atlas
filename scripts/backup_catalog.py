"""Create an exclusive snapshot or rehearse restoring it. Run from repository root."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
import zlib

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).resolve().parent))

from external_paths import external_path
from catalog_guard import (CATALOG, VERSIONS, VERSION_RULE, catalog_image_references, check_version_history, check_path, commit, digest, encoded, git, git_file_modes, git_files, local_files,
                           regular, snapshot, summary)

ROOT = Path(__file__).resolve().parents[1]
CHUNK = 65536

PUBLIC_FILES = {
    ".gitignore", ".github/workflows/ci.yml", "DESIGN.md", "DEVELOPMENT.md", "LICENSE",
    "README.md", "AGENTS.md", "docs/HANDOFF.md", "edgeone.json", "index.html", "package.json",
    "package-lock.json", "public/_headers", "public/404.html", "tsconfig.json", "tsconfig.node.json",
    "src/brand/book-car.svg", "public/favicon.svg", "public/favicon.ico",
    "public/apple-touch-icon.png", "public/site.webmanifest",
    "public/brand/ajian.png", "public/brand/ajian-120.png",
    "public/brand/icon-192.png", "public/brand/icon-512.png",
    "vercel.json", "vite.config.ts",
    "scripts/discontinued_blacklist.json", "scripts/requirements-test.txt",
    CATALOG, VERSIONS,
    "DEVELOPMENT-ARCHIVE.md", "docs/HANDOFF-ARCHIVE.md",
    "scripts/shared_rules.json",
    "scripts/tests/public_text_vectors.json",
    "scripts/tests/team_patch_vectors.json",
}
RESTORE_REQUIRED = {CATALOG, "scripts/validate_cars.py", "scripts/discontinued_blacklist.json"}


def allowed(name):
    check_path(name)
    return name in PUBLIC_FILES or bool(re.fullmatch(
        r"docs/development/[a-z0-9-]+\.md"
        r"|src/(?:components/|utils/(?:__tests__/)?|types/|config/)?[\w.-]+\.(?:ts|tsx|css)"
        r"|src/workbench/(?:(?:components|__tests__)/)?[A-Za-z0-9_][\w.-]*\.(?:ts|tsx|css)"
        r"|workbench_server/(?:tests/)?[A-Za-z0-9_][\w-]*\.py"
        r"|scripts/(?:tests/)?[\w-]+\.py"
        r"|public/images/(?:cars/|evidence/[\w-]+/)[\w.-]+\.webp", name))


def source(rev):
    # Check every name before requesting *any* file content. Unknown paths require review.
    names = git("ls-tree", "-rz", "--name-only", rev).decode().strip("\0").split("\0")
    check_version_history(rev, VERSIONS in names)
    required = RESTORE_REQUIRED | ({VERSION_RULE, "scripts/catalog_guard.py"} if VERSIONS in names else set())
    if "scripts/shared_rules.py" in names or "scripts/shared_rules.json" in names:
        required |= {"scripts/shared_rules.py", "scripts/shared_rules.json"}
    missing = required.difference(names)
    if missing:
        raise ValueError(f"missing restore dependencies: {sorted(missing)}")
    if len(set(n.casefold() for n in names)) != len(names) or not all(map(allowed, names)):
        raise ValueError("unexpected or colliding path; review the public file allowlist")
    if VERSIONS in names:
        dependencies = {VERSIONS, VERSION_RULE, "scripts/catalog_guard.py"}
        if git_file_modes(rev, *dependencies) != {name: "100644" for name in dependencies}:
            raise ValueError("version restore files must be regular 100644 blobs")
    return git_files(rev)


def create(base, rev):
    files = source(rev)
    s = snapshot(files, rev)
    for entry in s["cars"].values():
        for path, _ in catalog_image_references(entry["record"]):
            if path not in s["images"]:
                raise ValueError(f"missing restore image: {path}")
    base = external_path(base, ROOT)
    for parent in [*reversed(base.parents), base]:
        if not parent.exists():
            parent.mkdir()
        regular(parent)
    now = datetime.now(timezone.utc)
    folder = Path(tempfile.mkdtemp(prefix=f"{now:%Y%m%dT%H%M%SZ}-{rev[:12]}-", dir=base))
    archive = folder / "source.zip"
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    manifest = encoded(s)
    hashes = "".join(f"{digest(data)}  {name}\n" for name, data in sorted(files.items())).encode()
    meta = {"createdUTC": now.isoformat(), "commit": rev, "tree": git("rev-parse", rev + "^{tree}").decode().strip(),
            "archive": archive_digest(archive, files), "baseline": digest(manifest), "hashes": digest(hashes)}
    for name, raw in (("baseline.json", manifest), ("files.sha256", hashes), ("backup-metadata.json", encoded(meta))):
        with (folder / name).open("xb") as f:
            f.write(raw)
    return folder


def archive_digest(archive, trusted):
    # Bound the container as well as each body. Allow header overhead and
    # incompressible DEFLATE blocks relative to the independently read tree.
    budget = 65536 + sum(len(data) + len(data) // 10 + 4096 for data in trusted.values())
    sha = hashlib.sha256()
    with archive.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            budget -= len(chunk)
            if budget < 0:
                raise ValueError("archive exceeds trusted size budget")
            sha.update(chunk)
    return sha.hexdigest()


def checked_contents(z, info, original):
    # Read one byte beyond the expected size so a short declared length
    # cannot turn a longer DEFLATE member into a matching prefix.
    member = copy.copy(info)
    if member.compress_type == zipfile.ZIP_DEFLATED:
        member.file_size = len(original) + 1
    data = bytearray()
    try:
        with z.open(member) as source:
            while chunk := source.read(min(CHUNK, len(original) - len(data) + 1)):
                if original[len(data):len(data) + len(chunk)] != chunk:
                    raise ValueError(f"changed blob: {info.filename}")
                data.extend(chunk)
    except (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError) as exc:
        raise ValueError("invalid archive contents") from exc
    if len(data) != len(original):
        raise ValueError(f"changed blob: {info.filename}")
    return data


def extract(archive, dest, trusted):
    with zipfile.ZipFile(archive) as z:
        seen = set()
        for info in z.infolist():
            name = info.orig_filename
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (not allowed(name) or name not in trusted or name in seen or info.filename != name
                    or kind not in (0, stat.S_IFREG) or info.external_attr & 0x400
                    or info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or (info.compress_type == zipfile.ZIP_STORED and info.compress_size != info.file_size)
                    or info.file_size != len(trusted[name])):
                raise ValueError("invalid archive member")
            seen.add(name)
        if seen != set(trusted):
            raise ValueError("missing archive members")
        for name, original in trusted.items():
            output = dest / name
            if not output.resolve().is_relative_to(dest.resolve()):
                raise ValueError("outside restore directory")
            data = checked_contents(z, z.getinfo(name), original)
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as f:
                f.write(data)


def rehearse(folder, rev):
    folder = external_path(folder, ROOT)
    trusted = source(rev)
    for name in ("backup-metadata.json", "source.zip", "baseline.json", "files.sha256"):
        path = external_path(folder / name, ROOT)
        if not path.is_file():
            raise ValueError("missing backup file")
    if (folder / "backup-metadata.json").stat().st_size > CHUNK:
        raise ValueError("oversized backup metadata")
    meta = json.loads((folder / "backup-metadata.json").read_bytes())
    if meta["commit"] != rev or meta["tree"] != git("rev-parse", rev + "^{tree}").decode().strip():
        raise ValueError("unexpected backup revision")
    archive = folder / "source.zip"
    if archive_digest(archive, trusted) != meta["archive"]:
        raise ValueError("archive digest mismatch")
    manifest = encoded(snapshot(trusted, rev))
    hashes = "".join(f"{digest(blob)}  {name}\n" for name, blob in sorted(trusted.items())).encode()
    for name, expected in (("baseline.json", manifest), ("files.sha256", hashes)):
        with (folder / name).open("rb") as stream:
            if stream.read(len(expected) + 1) != expected:
                raise ValueError("manifest differs from trusted revision")
    if digest(manifest) != meta["baseline"] or digest(hashes) != meta["hashes"]:
        raise ValueError("manifest digest mismatch")
    with tempfile.TemporaryDirectory(prefix="safecar-restore-") as temp:
        dest = Path(temp)
        extract(archive, dest, trusted)
        actual = "".join(f"{digest((dest / n).read_bytes())}  {n}\n" for n in sorted(trusted))
        if actual.encode() != hashes:
            raise ValueError("restored file digest mismatch")
        print("ARCHIVE_VERIFIED", len(trusted), "files", meta["archive"])
        restored = snapshot(local_files(dest), rev)
        if encoded(restored) != manifest:
            raise ValueError("restored record or image mismatch")
        # Only execute code verified byte-for-byte against the operator's trusted revision.
        subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "scripts/validate_cars.py"],
                       check=True, cwd=dest, stdin=subprocess.DEVNULL, timeout=180)
        print("RESTORE_PASS", len(trusted), "files", summary(restored), "archive", meta["archive"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backup", "restore-check"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--ref", required=True, help="trusted Git commit, never an unreviewed PR")
    args = parser.parse_args()
    revision = commit(args.ref)
    if args.command == "backup":
        print("ARCHIVE_CREATED", create(args.path, revision))
    else:
        rehearse(args.path, revision)
