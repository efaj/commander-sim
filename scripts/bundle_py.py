"""Bundle pure-Python `commander_sim` modules into a deterministic zip for Pyodide."""

from __future__ import annotations

from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "commander_sim"
OUT_ZIP = ROOT / "web" / "public" / "py" / "commander_sim.zip"


def build_bundle() -> Path:
    OUT_ZIP.parent.mkdir(parents=True, exist_ok=True)
    py_files = sorted(PKG_DIR.glob("*.py"), key=lambda p: p.name)
    if not py_files:
        raise RuntimeError(f"No Python files found in {PKG_DIR}")
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in py_files:
            arcname = f"commander_sim/{path.name}"
            info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, path.read_bytes())
    size_kb = OUT_ZIP.stat().st_size / 1024
    print(f"Bundled {len(py_files)} modules -> {OUT_ZIP} ({size_kb:.1f} KiB)")
    return OUT_ZIP


if __name__ == "__main__":
    build_bundle()
