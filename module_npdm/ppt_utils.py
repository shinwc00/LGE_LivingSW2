from pathlib import Path
from typing import List, Tuple
from .config import DEBUG_PPT
from .hex_utils import build_checksum_patterns

def _powerpoint_com_available() -> bool:
    try:
        import win32com.client  # type: ignore
        if DEBUG_PPT: print("[ppt] pywin32 사용 가능 (COM OK)")
        return True
    except Exception as e1:
        if DEBUG_PPT: print(f"[ppt] pywin32 불가: {e1}")
        try:
            import comtypes.client  # type: ignore
            if DEBUG_PPT: print("[ppt] comtypes 사용 가능 (COM OK)")
            return True
        except Exception as e2:
            if DEBUG_PPT: print(f"[ppt] comtypes 불가: {e2}")
            return False

def search_and_export_slides_via_com(ppt_path: Path, patterns: List[str], export_dir: Path) -> Tuple[List[int], List[Path]]:
    slides_found: List[int] = []
    images: List[Path] = []
    patterns_ci = [p.lower() for p in patterns if p]
    try:
        try:
            import win32com.client as win32  # type: ignore
            if DEBUG_PPT: print(f"[ppt] PowerPoint COM(win32com) 시도: {ppt_path.name}")
            pp = win32.gencache.EnsureDispatch("PowerPoint.Application")
        except Exception:
            from comtypes.client import CreateObject  # type: ignore
            if DEBUG_PPT: print(f"[ppt] PowerPoint COM(comtypes) 시도: {ppt_path.name}")
            pp = CreateObject("PowerPoint.Application")

        pp.Visible = True
        pres = None
        for with_win in (False, True):
            try:
                if DEBUG_PPT: print(f"[ppt] Presentations.Open(WithWindow={with_win})")
                pres = pp.Presentations.Open(str(ppt_path), WithWindow=with_win, ReadOnly=True)
                break
            except Exception as e:
                if DEBUG_PPT: print(f"[ppt] Open 실패(WithWindow={with_win}): {e}")
        if pres is None:
            try: pp.Quit()
            except Exception: pass
            return [], []

        def _get_text_from_shape(sh):
            txts = []
            try:
                if getattr(sh, "HasTextFrame", 0) and sh.TextFrame.HasText:
                    txts.append(str(sh.TextFrame.TextRange.Text))
            except Exception:
                pass
            try:
                if getattr(sh, "HasTable", 0):
                    rows = sh.Table.Rows.Count
                    cols = sh.Table.Columns.Count
                    for r in range(1, rows + 1):
                        for c in range(1, cols + 1):
                            try:
                                tr = sh.Table.Cell(r, c).Shape.TextFrame.TextRange
                                if tr is not None:
                                    txts.append(str(tr.Text))
                            except Exception:
                                pass
            except Exception:
                pass
            return "\n".join(txts)

        for i in range(1, pres.Slides.Count + 1):
            slide = pres.Slides(i)
            found = False
            for sh in slide.Shapes:
                text = (_get_text_from_shape(sh) or "").lower()
                if text and any(p in text for p in patterns_ci):
                    found = True; break
            if found:
                slides_found.append(i)
                out = export_dir / f"{ppt_path.stem}_slide{i}.png"
                if DEBUG_PPT: print(f"[ppt] slide {i} 일치 → Export {out.name}")
                slide.Export(str(out), "PNG", 1920, 1080)
                images.append(out)

        pres.Close(); pp.Quit()
    except Exception as e:
        print(f"[ppt-export] PowerPoint COM 처리 실패: {e}")

    if DEBUG_PPT:
        print(f"[ppt] 결과: slides={slides_found} images={len(images)}")
    return slides_found, images

def search_pptx_text_only(pptx_path: Path, patterns: List[str]) -> List[int]:
    try:
        from pptx import Presentation  # type: ignore
    except Exception:
        return []
    prs = Presentation(str(pptx_path))
    pat = [p.lower() for p in patterns if p]
    hits: list[int] = []
    for idx, slide in enumerate(prs.slides, start=1):
        found = False
        for sh in slide.shapes:
            try:
                if sh.has_text_frame and any(p in sh.text_frame.text.lower() for p in pat):
                    found = True; break
                if hasattr(sh, "has_table") and sh.has_table:
                    for row in sh.table.rows:
                        for cell in row.cells:
                            if any(p in (cell.text or "").lower() for p in pat):
                                found = True; break
                        if found: break
            except Exception:
                pass
        if found:
            hits.append(idx)
    return hits

def find_checksum_in_ppt_and_export(ppt_path: Path, checksum_patterns, export_dir: Path):
    ext = ppt_path.suffix.lower()
    if _powerpoint_com_available():
        return search_and_export_slides_via_com(ppt_path, checksum_patterns, export_dir)
    if ext == ".pptx":
        slides = search_pptx_text_only(ppt_path, checksum_patterns)
        return slides, []
    return [], []
