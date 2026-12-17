"""Create an exclusive snapshot or rehearse restoring it. Run from repository root."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import zipfile
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.path.append(str(Path(__file__).resolve().parent))

from catalog_guard import (CATALOG, VERSIONS, VERSION_RULE, check_version_history, check_path, commit, digest, encoded, git, git_file_modes, git_files, local_files,
                           regular, snapshot, summary)

PUBLIC_FILES = {
    ".gitignore", ".github/workflows/ci.yml", "DESIGN.md", "DEVELOPMENT.md", "LICENSE",
    "README.md", "AGENTS.md", "docs/HANDOFF.md", "edgeone.json", "index.html", "package.json",
    "package-lock.json", "public/_headers", "tsconfig.json", "tsconfig.node.json",
    "vercel.json", "vite.config.ts", "scripts/approval_policy.json",
    "scripts/discontinued_blacklist.json", "scripts/requirements-test.txt",
    "scripts/trusted_approvers.pub", CATALOG, VERSIONS,
}
RESTORE_REQUIRED = {CATALOG, "scripts/validate_cars.py", "scripts/discontinued_blacklist.json"}


def allowed(name):
    check_path(name)
    return name in PUBLIC_FILES or bool(re.fullmatch(
        r"src/(?:components/|utils/(?:__tests__/)?|types/|config/)?[\w.-]+\.(?:ts|tsx|css)"
        r"|src/workbench/(?:(?:components|__tests__)/)?[A-Za-z0-9_][\w.-]*\.(?:ts|tsx|css)"
        r"|workbench_server/(?:tests/)?[A-Za-z0-9_][\w-]*\.py"
        r"|scripts/(?:tests/)?[\w-]+\.py"
        r"|public/images/(?:cars/|evidence/[\w-]+/)[\w.-]+\.webp", name))


def source(rev):
    # Check every name before requesting *any* file content. Unknown paths require review.
    names = git("ls-tree", "-rz", "--name-only", rev).decode().strip("\0").split("\0")
    check_version_history(rev, VERSIONS in names)
    required = RESTORE_REQUIRED | ({VERSION_RULE, "scripts/catalog_guard.py"} if VERSIONS in names else set())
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
        car = entry["record"]
        urls = [asset["url"] for asset in car.get("evidenceImages", [])]
        if car.get("imageUrl") is not None:
            urls.append(car["imageUrl"])
        for url in urls:
            path = "public" + urlsplit(url).path
            if path not in s["images"]:
                raise ValueError(f"missing restore image: {path}")
    base = base.absolute()
    if ".." in base.parts or base.resolve().is_relative_to(Path.cwd().resolve()):
        raise ValueError("backup must be outside the repository")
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
            "archive": digest(archive.read_bytes()), "baseline": digest(manifest), "hashes": digest(hashes)}
    for name, raw in (("baseline.json", manifest), ("files.sha256", hashes), ("backup-metadata.json", encoded(meta))):
        with (folder / name).open("xb") as f:
            f.write(raw)
    return folder


def extract(archive, dest, trusted):
    with zipfile.ZipFile(archive) as z:
        seen = set()
        for info in z.infolist():
            name = info.orig_filename
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (not allowed(name) or name not in trusted or name in seen or info.filename != name
                    or kind not in (0, stat.S_IFREG) or info.external_attr & 0x400
                    or info.file_size != len(trusted[name])):
                raise ValueError("invalid archive member")
            seen.add(name)
        if seen != set(trusted):
            raise ValueError("missing archive members")
        for name, original in trusted.items():
            output = dest / name
            if not output.resolve().is_relative_to(dest.resolve()):
                raise ValueError("outside restore directory")
            data = z.read(name)
            if digest(data) != digest(original):
                raise ValueError(f"changed blob: {name}")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as f:
                f.write(data)


def rehearse(folder, rev):
    trusted = source(rev)
    regular(folder)
    for name in ("backup-metadata.json", "source.zip", "baseline.json", "files.sha256"):
        regular(folder / name)
    meta = json.loads((folder / "backup-metadata.json").read_bytes())
    if meta["commit"] != rev or meta["tree"] != git("rev-parse", rev + "^{tree}").decode().strip():
        raise ValueError("unexpected backup revision")
    archive = folder / "source.zip"
    if digest(archive.read_bytes()) != meta["archive"]:
        raise ValueError("archive digest mismatch")
    manifest = (folder / "baseline.json").read_bytes()
    hashes = (folder / "files.sha256").read_bytes()
    if digest(manifest) != meta["baseline"] or digest(hashes) != meta["hashes"]:
        raise ValueError("manifest digest mismatch")
    if encoded(snapshot(trusted, rev)) != manifest:
        raise ValueError("manifest differs from trusted revision")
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
                       check=True, cwd=dest, stdin=subprocess.DEVNULL, timeout=180,
                       env={k: v for k, v in os.environ.items() if k != "CATALOG_APPROVAL_BUNDLE"})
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
