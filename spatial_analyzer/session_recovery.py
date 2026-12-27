"""Prepare a separate working copy after joint review of a missing integrity record.

See docs/SPECIFICATION.md, Wohnzimmer im Fenster (#284), for the recovery procedure.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .guided_session import integrity_sidecar_path, load_manifest
from .session_integrity import UNPROVEN, checksum


def prepare(source: Path, folder: Path, expected: str, decision: str) -> Path:
    """Never overwrite anything, never attest to the history of the recovered file."""
    side = integrity_sidecar_path(source)
    if source.is_symlink() or side.exists() or side.is_symlink():
        raise ValueError("Nur bei fehlender Prüfdatei und unverknüpftem Manifest zulässig.")
    raw = source.read_bytes()
    if not decision.strip() or checksum(raw) != expected:
        raise ValueError("Klärungsvermerk fehlt oder vereinbarte SHA-256 stimmt nicht.")
    session = load_manifest(source)
    if session._loaded_sha != expected:
        raise ValueError("Quelle während der Prüfung geändert.")
    data = json.loads(raw)
    if not session.is_legacy:
        warnings = data.setdefault("resume_warnings", [])
        if UNPROVEN not in warnings:
            warnings.append(UNPROVEN)
        data["integrity_required"] = True
    # Legacy forbids resume_warnings. Its separate successor always carries UNPROVEN.
    payload = raw if session.is_legacy else json.dumps(data, ensure_ascii=False, indent=2).encode()
    target = folder / source.name
    proof = integrity_sidecar_path(target)
    report = folder / (source.name + ".klaerung")
    folder.mkdir(exist_ok=True)
    if any(p.exists() or p.is_symlink() for p in (target, proof, report)):
        raise ValueError("Anderen Arbeitsordner wählen. Ziel ist bereits belegt.")
    now = datetime.now(timezone.utc).isoformat()
    record = dict(manifest_name=target.name, run_id=session.run_id, n_entries=len(session.entries),
                  sha256=checksum(payload), written_at=now, unproven=True)
    with report.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(dict(quelle=source.name, original_sha256=expected, klaerung=decision,
                       hinweis=UNPROVEN, kopie=record), stream, indent=2, ensure_ascii=False)
    with target.open("xb") as stream:
        stream.write(payload)
    # Validate referenced audio and assignments at the destination before enabling resume.
    copy = load_manifest(target)
    if copy._loaded_sha != record["sha256"] or source.read_bytes() != raw or side.exists() or side.is_symlink():
        raise ValueError("Dateistand während der Klärung geändert.")
    with proof.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(record, stream, indent=2)
    copy.check_previous(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fehlende Prüfdatei nach gemeinsamer Klärung. Nur eine neue Kopie vorbereiten. "
                    "Zugehörige Notizen und Audiodaten zuvor getrennt ins Ziel kopieren.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("zielordner", type=Path)
    parser.add_argument("--sha256", required=True, help="Gemeinsam geprüfter Sollwert der Quelldatei")
    parser.add_argument("--vermerk", required=True, help="Wer hat wann welche Belege abgeglichen?")
    args = parser.parse_args()
    try:
        print(prepare(args.manifest, args.zielordner, args.sha256, args.vermerk))
    except (OSError, ValueError, KeyError) as exc:
        parser.error(f"Stopp. {exc} Teilkopie nicht verwenden.")
    print(UNPROVEN)


if __name__ == "__main__":
    main()
