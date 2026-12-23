"""Backup script: online snapshot, integrity verification and safe restore."""

from __future__ import annotations

import importlib.util
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "backup.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("accesslens_backup_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_db(path: Path, marks: list[str]) -> None:
    connection = sqlite3.connect(str(path))
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE scans (id TEXT PRIMARY KEY, status TEXT)")
        for mark in marks:
            connection.execute("INSERT INTO scans VALUES (?, 'completed')", (mark,))
        connection.commit()
    finally:
        connection.close()


def test_backup_verify_and_restore_round_trip(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    evidence = tmp_path / "evidence"
    out = tmp_path / "backups"
    (evidence / "scan-1").mkdir(parents=True)
    (evidence / "scan-1" / "page.png").write_bytes(b"\x89PNG fake")
    make_db(db, ["scan-a", "scan-b"])

    backup = load_script()
    archive = backup.create_backup(db, evidence, out)
    assert archive.is_file()
    info = backup.verify_backup(archive)
    assert info["integrity_check"] == "ok"
    assert info["actual_counts"]["scans"] == 2
    assert info["evidence_files"] == 1
    assert info["evidence_included"] is True

    # Change the live data, then restore. The changed state is kept in a safety copy.
    connection = sqlite3.connect(str(db))
    connection.execute("INSERT INTO scans VALUES ('scan-late', 'completed')")
    connection.commit()
    connection.close()

    result = backup.restore_backup(archive, db, evidence, out, force=True)
    assert result["safety_backup"] is not None
    assert Path(result["safety_backup"]).is_file()
    assert result["restored_evidence_files"] == 1
    assert result["manifest"]["counts"]["scans"] == 2

    connection = sqlite3.connect(str(db))
    ids = [row[0] for row in connection.execute("SELECT id FROM scans ORDER BY id")]
    connection.close()
    assert ids == ["scan-a", "scan-b"]

    safety = sqlite3.connect(result["safety_backup"])
    safety_ids = [row[0] for row in safety.execute("SELECT id FROM scans ORDER BY id")]
    safety.close()
    assert safety_ids == ["scan-a", "scan-b", "scan-late"]


def test_restore_requires_force_and_damaged_archives_are_rejected(tmp_path: Path) -> None:
    db = tmp_path / "app.db"
    evidence = tmp_path / "evidence"
    out = tmp_path / "backups"
    make_db(db, ["scan-a"])
    backup = load_script()
    archive = backup.create_backup(db, evidence, out, include_evidence=False)

    with pytest.raises(backup.BackupError):
        backup.restore_backup(archive, db, evidence, out, force=False)

    raw = archive.read_bytes()
    damaged = tmp_path / "damaged.zip"
    mutated = bytearray(raw)
    middle = len(mutated) // 2
    mutated[middle] ^= 0xFF
    damaged.write_bytes(bytes(mutated))
    with pytest.raises(backup.BackupError):
        backup.verify_backup(damaged)


def test_cli_backup_and_verify_commands(tmp_path: Path) -> None:
    db = tmp_path / "cli.db"
    out = tmp_path / "backups"
    make_db(db, ["scan-a"])

    created = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "backup",
            "--db",
            str(db),
            "--evidence",
            str(tmp_path / "no-evidence"),
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert created.returncode == 0, created.stderr
    archives = list(out.glob("accesslens-*.zip"))
    assert len(archives) == 1

    verified = subprocess.run(
        [sys.executable, str(SCRIPT), "verify", str(archives[0])],
        capture_output=True,
        text=True,
        check=False,
    )
    assert verified.returncode == 0, verified.stderr
    assert "OK:" in verified.stdout
    assert "scans=1" in verified.stdout
