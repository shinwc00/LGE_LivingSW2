from pathlib import Path

def list_new_files_since(dir_path: Path, since_ts: float):
    out = []
    if dir_path.exists():
        for p in dir_path.glob("*"):
            try:
                if p.is_file() and p.stat().st_mtime >= since_ts:
                    out.append(p)
            except Exception:
                pass
    return sorted(out, key=lambda p: p.stat().st_mtime)

def _ext_set(exts):
    s = set()
    for e in exts:
        e = e.strip()
        if not e:
            continue
        if not e.startswith("."):
            e = "." + e
        s.add(e.lower())
    return s

def find_files_by_ext(dir_path: Path, exts) -> list[Path]:
    targets = []
    if dir_path.exists():
        es = _ext_set(exts)
        for p in dir_path.glob("*"):
            try:
                if p.is_file() and p.suffix.lower() in es:
                    targets.append(p)
            except Exception:
                pass
    return sorted(targets, key=lambda p: p.name.lower())

def cleanup_files(dir_path: Path, exts) -> int:
    removed = 0
    for p in find_files_by_ext(dir_path, exts):
        try:
            p.unlink(missing_ok=True)
            removed += 1
        except Exception as e:
            print(f"[cleanup] 삭제 실패: {p} ({e})")
    return removed
