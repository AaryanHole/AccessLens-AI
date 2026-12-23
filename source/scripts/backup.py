#!/usr/bin/env python3
"""Backup, verify and restore the AccessLens SQLite database and evidence store.

Standard library only; run it with the backend virtualenv Python:

    python scripts/backup.py backup
    python scripts/backup.py list
    python scripts/backup.py verify backups/accesslens-YYYYMMDD-HHMMSS.zip
    python scripts/backup.py restore backups/accesslens-YYYYMMDD-HHMMSS.zip --force

``backup`` uses SQLite's online backup API, so it is safe while the server is
running. The copy is integrity-checked and stored in one zip archive with a
manifest and, by default, the evidence folder.

``restore`` verifies the archive first, saves the current database to
``backups/pre-restore-*.db`` (unless the target is empty), and then replaces
the database. Stop the server before restoring: stale WAL files are removed and
an open connection would otherwise keep writing to the old database.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
DEFAULT_DB = BACKEND_DIR / "data" / "accesslens.db"
DEFAULT_EVIDENCE = BACKEND_DIR / "data" / "evidence"
DEFAULT_OUT = PROJECT_ROOT / "backups"

SQLITE_PREFIX = "sqlite+aiosqlite:///"
COUNTED_TABLES = (
    "scans",
    "issues",
    "issue_nodes",
    "explanations",
    "repairs",
    "verifications",
)
MANIFEST_NAME = "manifest.json"
DB_MEMBER = "accesslens.db"
EVIDENCE_PREFIX = "evidence/"
FORMAT_VERSION = 1


class BackupError(RuntimeError):
    """A backup, verification or restore step failed."""


def _env_value(name: str) -> str | None:
    """Process environment first, then the project ``.env`` file (no expansion)."""
    if name in os.environ:
        return os.environ[name].strip()
    env_file = PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return None
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == name:
            return value.strip().strip('"').strip("'")
    return None


def _resolve_db(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    url = _env_value("ACCESSLENS_DATABASE_URL")
    if url and url.startswith(SQLITE_PREFIX):
        raw = url[len(SQLITE_PREFIX) :]
        if raw and raw != ":memory:":
            path = Path(raw)
            return path if path.is_absolute() else (BACKEND_DIR / path).resolve()
    return DEFAULT_DB


def _resolve_evidence(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve()
    value = _env_value("ACCESSLENS_EVIDENCE_DIR")
    if value:
        path = Path(value)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()
    return DEFAULT_EVIDENCE


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _ro_uri(path: Path) -> str:
    """Read-only SQLite URI that works with Windows drive letters."""
    return f"{path.resolve().as_uri()}?mode=ro"


def _integrity(path: Path) -> str:
    connection = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        rows = connection.execute("PRAGMA integrity_check").fetchall()
    finally:
        connection.close()
    return "; ".join(str(row[0]) for row in rows)


def _table_counts(path: Path) -> dict[str, int | None]:
    connection = sqlite3.connect(_ro_uri(path), uri=True)
    try:
        counts: dict[str, int | None] = {}
        for table in COUNTED_TABLES:
            try:
                counts[table] = int(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
            except sqlite3.Error:
                counts[table] = None
        return counts
    finally:
        connection.close()


def snapshot_database(source: Path, destination: Path) -> None:
    """Consistent copy through SQLite's online backup API (safe under WAL)."""
    if not source.is_file():
        raise BackupError(f"Database not found: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(str(source))
    try:
        dst = sqlite3.connect(str(destination))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def create_backup(
    db_path: Path,
    evidence_dir: Path,
    out_dir: Path,
    *,
    include_evidence: bool = True,
) -> Path:
    if not db_path.is_file():
        raise BackupError(f"Database not found: {db_path}")

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = _timestamp()
    archive = out_dir / f"accesslens-{stamp}.zip"
    counter = 2
    while archive.exists():
        archive = out_dir / f"accesslens-{stamp}-{counter}.zip"
        counter += 1

    with tempfile.TemporaryDirectory(prefix="accesslens-backup-") as tmp:
        snapshot = Path(tmp) / DB_MEMBER
        snapshot_database(db_path, snapshot)

        integrity = _integrity(snapshot)
        if integrity.lower() != "ok":
            raise BackupError(f"Backup copy failed PRAGMA integrity_check: {integrity}")

        evidence_files: list[tuple[Path, str]] = []
        evidence_bytes = 0
        if include_evidence and evidence_dir.is_dir():
            for file in sorted(evidence_dir.rglob("*")):
                if file.is_file():
                    relative = file.relative_to(evidence_dir).as_posix()
                    evidence_files.append((file, f"{EVIDENCE_PREFIX}{relative}"))
                    evidence_bytes += file.stat().st_size

        manifest = {
            "format": FORMAT_VERSION,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source_database": db_path.name,
            "sqlite_version": sqlite3.sqlite_version,
            "database_bytes": snapshot.stat().st_size,
            "database_sha256": _sha256(snapshot),
            "integrity_check": integrity,
            "counts": _table_counts(snapshot),
            "evidence_included": bool(evidence_files),
            "evidence_files": len(evidence_files),
            "evidence_bytes": evidence_bytes,
        }

        partial = archive.with_suffix(".zip.partial")
        with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as bundle:
            bundle.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2) + "\n")
            bundle.write(snapshot, DB_MEMBER)
            for file, arcname in evidence_files:
                bundle.write(file, arcname)
        partial.replace(archive)

    return archive


def _read_manifest(bundle: zipfile.ZipFile) -> dict:
    try:
        manifest = json.loads(bundle.read(MANIFEST_NAME).decode("utf-8"))
    except KeyError as exc:
        raise BackupError("Archive has no manifest.json.") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise BackupError("Archive manifest.json is not valid JSON.") from exc
    if manifest.get("format") != FORMAT_VERSION:
        raise BackupError(f"Unsupported backup format: {manifest.get('format')!r}")
    if DB_MEMBER not in bundle.namelist():
        raise BackupError("Archive has no accesslens.db.")
    return manifest


def _extract_verified_db(bundle: zipfile.ZipFile, manifest: dict, destination: Path) -> None:
    with bundle.open(DB_MEMBER) as source, destination.open("wb") as target:
        shutil.copyfileobj(source, target)
    if _sha256(destination) != manifest.get("database_sha256"):
        raise BackupError("Checksum mismatch: the archived database is damaged.")
    integrity = _integrity(destination)
    if integrity.lower() != "ok":
        raise BackupError(f"Archived database failed PRAGMA integrity_check: {integrity}")


def verify_backup(archive: Path) -> dict:
    if not archive.is_file():
        raise BackupError(f"Backup archive not found: {archive}")
    try:
        with zipfile.ZipFile(archive) as bundle:
            manifest = _read_manifest(bundle)
            bad = bundle.testzip()
            if bad is not None:
                raise BackupError(f"Archive member failed its CRC check: {bad}")
            with tempfile.TemporaryDirectory(prefix="accesslens-verify-") as tmp:
                extracted = Path(tmp) / DB_MEMBER
                _extract_verified_db(bundle, manifest, extracted)
                actual_counts = _table_counts(extracted)
            return {**manifest, "verified": True, "actual_counts": actual_counts}
    except BackupError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError) as exc:
        raise BackupError(f"Archive is damaged or unreadable: {archive} ({exc})") from exc


def _safe_member(name: str) -> bool:
    if name.startswith("/") or name.startswith("\\") or ":" in name.split("/")[0]:
        return False
    return ".." not in Path(name).parts


def restore_backup(
    archive: Path,
    db_path: Path,
    evidence_dir: Path,
    out_dir: Path,
    *,
    force: bool,
    restore_evidence: bool = True,
) -> dict:
    manifest = verify_backup(archive)

    safety: Path | None = None
    if db_path.exists():
        if not force:
            raise BackupError(
                f"Refusing to overwrite {db_path} without --force. "
                "Stop the AccessLens server before restoring."
            )
        out_dir.mkdir(parents=True, exist_ok=True)
        safety = out_dir / f"pre-restore-{_timestamp()}.db"
        counter = 2
        while safety.exists():
            safety = out_dir / f"pre-restore-{_timestamp()}-{counter}.db"
            counter += 1
        snapshot_database(db_path, safety)

    db_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="accesslens-restore-") as tmp:
            extracted = Path(tmp) / DB_MEMBER
            evidence_count = 0
            with zipfile.ZipFile(archive) as bundle:
                _extract_verified_db(bundle, manifest, extracted)

                # Copy next to the target and replace atomically on the same volume.
                staged = db_path.with_name(f".{db_path.name}.restore-tmp")
                shutil.copyfile(extracted, staged)
                for suffix in ("-wal", "-shm"):
                    stale = db_path.with_name(db_path.name + suffix)
                    if stale.exists():
                        stale.unlink()
                staged.replace(db_path)

                if restore_evidence and manifest.get("evidence_included"):
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    root = evidence_dir.resolve()
                    for member in bundle.namelist():
                        if not member.startswith(EVIDENCE_PREFIX) or member.endswith("/"):
                            continue
                        if not _safe_member(member):
                            raise BackupError(f"Unsafe path in archive: {member}")
                        relative = member[len(EVIDENCE_PREFIX) :]
                        target = (root / relative).resolve()
                        if root not in target.parents:
                            raise BackupError(f"Unsafe path in archive: {member}")
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with bundle.open(member) as source, target.open("wb") as output:
                            shutil.copyfileobj(source, output)
                        evidence_count += 1
    except BackupError:
        raise
    except (zipfile.BadZipFile, zlib.error, EOFError, OSError) as exc:
        raise BackupError(f"Archive is damaged or unreadable: {archive} ({exc})") from exc

    return {
        "restored_database": str(db_path),
        "restored_evidence_files": evidence_count,
        "safety_backup": str(safety) if safety else None,
        "manifest": manifest,
    }


def list_backups(out_dir: Path) -> list[dict]:
    if not out_dir.is_dir():
        return []
    rows = []
    for archive in sorted(out_dir.glob("accesslens-*.zip"), reverse=True):
        info = {"archive": str(archive), "bytes": archive.stat().st_size, "created_at": None}
        try:
            with zipfile.ZipFile(archive) as bundle:
                info["created_at"] = _read_manifest(bundle).get("created_at")
        except (BackupError, zipfile.BadZipFile):
            info["created_at"] = "unreadable"
        rows.append(info)
    return rows


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    backup_cmd = sub.add_parser("backup", help="Create a verified zip backup.")
    backup_cmd.add_argument("--db", help="SQLite database file (default: .env database).")
    backup_cmd.add_argument("--evidence", help="Evidence folder (default: .env evidence dir).")
    backup_cmd.add_argument("--out", default=str(DEFAULT_OUT), help="Backup folder.")
    backup_cmd.add_argument(
        "--no-evidence", action="store_true", help="Back up the database only."
    )

    verify_cmd = sub.add_parser("verify", help="Check an archive and its database.")
    verify_cmd.add_argument("archive")

    restore_cmd = sub.add_parser("restore", help="Restore an archive (stop the server first).")
    restore_cmd.add_argument("archive")
    restore_cmd.add_argument("--db", help="Target SQLite database file.")
    restore_cmd.add_argument("--evidence", help="Target evidence folder.")
    restore_cmd.add_argument("--out", default=str(DEFAULT_OUT), help="Folder for the safety copy.")
    restore_cmd.add_argument("--force", action="store_true", help="Allow overwriting a database.")
    restore_cmd.add_argument(
        "--no-evidence", action="store_true", help="Restore the database only."
    )

    list_cmd = sub.add_parser("list", help="List archives in the backup folder.")
    list_cmd.add_argument("--out", default=str(DEFAULT_OUT), help="Backup folder.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "backup":
            archive = create_backup(
                _resolve_db(args.db),
                _resolve_evidence(args.evidence),
                Path(args.out).resolve(),
                include_evidence=not args.no_evidence,
            )
            info = verify_backup(archive)
            counts = info["actual_counts"]
            print(f"Backup created and verified: {archive}")
            print(
                "  scans={scans} issues={issues} repairs={repairs} verifications={verifications}"
                " evidence_files={evidence_files}".format(**counts, **info)
            )
            return 0

        if args.command == "verify":
            info = verify_backup(Path(args.archive).resolve())
            print(f"OK: {args.archive}")
            print(
                "  created_at={created_at} integrity_check={integrity_check}"
                " scans={scans} issues={issues} repairs={repairs}"
                " evidence_files={evidence_files}".format(**info["actual_counts"], **info)
            )
            return 0

        if args.command == "restore":
            result = restore_backup(
                Path(args.archive).resolve(),
                _resolve_db(args.db),
                _resolve_evidence(args.evidence),
                Path(args.out).resolve(),
                force=args.force,
                restore_evidence=not args.no_evidence,
            )
            print(f"Restored database: {result['restored_database']}")
            print(f"Restored evidence files: {result['restored_evidence_files']}")
            if result["safety_backup"]:
                print(f"Previous database saved as: {result['safety_backup']}")
            print("Start the AccessLens server again.")
            return 0

        if args.command == "list":
            rows = list_backups(Path(args.out).resolve())
            if not rows:
                print("No backups found.")
            for row in rows:
                print(f"{row['created_at']}  {row['bytes']:>10}  {row['archive']}")
            return 0
    except BackupError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
