import re, asyncio, time
from pathlib import Path
from typing import Optional
from .hex_utils import build_checksum_patterns
from .ppt_utils import find_checksum_in_ppt_and_export
from .ui_utils import copy_to_clipboard, ask_yes_no, wait_enter, open_image_blocking

COLID_CACHE: dict[str, str] = {}

async def get_colid_by_header_text(page_ctx, header_text: str, max_swipes: int = 20) -> Optional[str]:
    header_text_norm = header_text.strip().lower()
    async def _scan_headers() -> Optional[str]:
        return await page_ctx.evaluate("""
            (targetText) => {
              const norm = s => (s||"").trim().toLowerCase();
              const headers = Array.from(document.querySelectorAll('.ag-header .ag-header-cell'));
              for (const h of headers) {
                const t1 = h.querySelector('.ag-header-cell-text');
                if (t1 && norm(t1.textContent) === targetText) return h.getAttribute('col-id');
                const t2 = h.querySelector('.ag-header-cell-label, .ag-header-group-text, .ag-header-cell-comp-wrapper');
                if (t2 && norm(t2.textContent) === targetText) return h.getAttribute('col-id');
              }
              return null;
            }
        """, header_text_norm)
    col_id = await _scan_headers()
    if col_id:
        return col_id
    viewport = page_ctx.locator(".ag-center-cols-viewport")
    for _ in range(max_swipes):
        try:
            await viewport.evaluate("el => el.scrollLeft = el.scrollLeft + Math.floor(el.clientWidth * 0.8)")
            await page_ctx.wait_for_timeout(120)
        except Exception:
            pass
        col_id = await _scan_headers()
        if col_id:
            return col_id
    col_id = await page_ctx.evaluate("""
        (targetText) => {
          const norm = s => (s||"").trim().toLowerCase();
          for (const sel of ['.ag-pinned-left-header .ag-header-cell',
                             '.ag-pinned-right-header .ag-header-cell']) {
            for (const h of document.querySelectorAll(sel)) {
              const t = h.querySelector('.ag-header-cell-text') || h;
              if (norm(t.textContent) === targetText) return h.getAttribute('col-id');
            }
          }
          return null;
        }
    """, header_text_norm)
    return col_id

async def _get_row_cell_by_colid(page_ctx, row_key, col_id: str):
    key, val = row_key
    row = page_ctx.locator(f'.ag-center-cols-container .ag-row[{key}="{val}"]').first
    if await row.count() > 0:
        cell = row.locator(f'.ag-cell[col-id="{col_id}"]')
        if await cell.count() > 0:
            return cell
    row = page_ctx.locator(f'.ag-pinned-right-cols-container .ag-row[{key}="{val}"]').first
    if await row.count() > 0:
        cell = row.locator(f'.ag-cell[col-id="{col_id}"]')
        if await cell.count() > 0:
            return cell
    row = page_ctx.locator(f'.ag-pinned-left-cols-container .ag-row[{key}="{val}"]').first
    if await row.count() > 0:
        cell = row.locator(f'.ag-cell[col-id="{col_id}"]')
        if await cell.count() > 0:
            return cell
    return None

async def resolve_colid(page_ctx, key: str) -> Optional[str]:
    if key in COLID_CACHE:
        return COLID_CACHE[key]
    if "." in key or key.startswith("outData"):
        COLID_CACHE[key] = key
        return key
    col_id = await get_colid_by_header_text(page_ctx, key)
    if col_id:
        COLID_CACHE[key] = col_id
    return col_id

async def read_row_values(page_ctx, row_key, cols_or_headers):
    result = {}
    for label in cols_or_headers:
        txt = ""
        try:
            col_id = await resolve_colid(page_ctx, label)
            if not col_id:
                result[label] = ""
                continue
            cell = await _get_row_cell_by_colid(page_ctx, row_key, col_id)
            if cell:
                try:
                    txt = (await cell.inner_text()).strip()
                except Exception:
                    txt = (await cell.text_content() or "").strip()
        except Exception:
            pass
        result[label] = txt
    return result

async def _rowkey_from_row_locator(row_loc):
    pair = await row_loc.evaluate("""(el) => {
      const attrs=['row-id','row-index','aria-rowindex'];
      for (const a of attrs){ const v=el.getAttribute(a); if(v!==null) return [a, v]; }
      return null;
    }""")
    return (pair[0], pair[1]) if pair else None

async def download_ppt_docs_from_below_rows(page_ctx, center_row, part_no_text: str,
                                            save_dir: Path, system_checksum_int, max_rows_to_check: int = 5):
    pn_col    = await resolve_colid(page_ctx, "outData.partNo")
    fn_col    = await resolve_colid(page_ctx, "outData.attachFileName")
    usage_col = await resolve_colid(page_ctx, "Usage Description")
    if not fn_col:
        print(f"[{part_no_text}] PPT 탐색 실패: File Name 컬럼(col-id) 미확인")
        return

    patterns = build_checksum_patterns(system_checksum_int) if system_checksum_int is not None else []

    for j in range(1, max_rows_to_check + 1):
        row_j = center_row.locator(f'xpath=following-sibling::*[contains(@class,"ag-row")][{j}]')
        if await row_j.count() == 0:
            break
        row_key = await _rowkey_from_row_locator(row_j)
        if not row_key:
            continue

        # 같은 P/No 블록 유지 확인
        if pn_col:
            pn_cell = await _get_row_cell_by_colid(page_ctx, row_key, pn_col)
            if pn_cell:
                try:
                    pn_text = (await pn_cell.inner_text()).strip().replace("\xa0", " ")
                except Exception:
                    pn_text = ((await pn_cell.text_content()) or "").strip().replace("\xa0", " ")
                if pn_text and (pn_text != part_no_text):
                    break

        # 파일명
        fn_cell = await _get_row_cell_by_colid(page_ctx, row_key, fn_col)
        if not fn_cell:
            continue
        try:
            fname = (await fn_cell.inner_text()).strip()
        except Exception:
            fname = ((await fn_cell.text_content()) or "").strip()
        ext = Path(fname).suffix.lower()
        if ext not in (".ppt", ".pptx"):
            continue

        # usage가 SW 도면/SW Document인 경우만 (원하면 완화 가능)
        if usage_col:
            uc = await _get_row_cell_by_colid(page_ctx, row_key, usage_col)
            if uc:
                try:
                    ut = (await uc.inner_text()).strip()
                except Exception:
                    ut = ((await uc.text_content()) or "").strip()
                if not (("SW 도면" in ut) or ("SW Document" in ut)):
                    continue

        # Save As
        link = fn_cell.locator("a").first
        target = link if await link.count() > 0 else fn_cell

        copied = copy_to_clipboard(str(save_dir))
        print(f"[{part_no_text}] PPT 경로를 클립보드에 "
              f"{'복사했습니다 → Save As 창에 Ctrl+V' if copied else '복사 실패 → 수동 입력:'} {save_dir}")

        await target.scroll_into_view_if_needed()
        await asyncio.sleep(0.2)
        started_at = time.time()
        await target.dblclick()

        await wait_enter(f"[{part_no_text}] PPT 저장 완료 후 Enter → 다음 단계 진행")

        # 새 파일 감지
        from .fs_utils import list_new_files_since
        new_files = list_new_files_since(save_dir, since_ts=started_at - 1.0)
        ppt_files = [p for p in new_files if p.suffix.lower() in (".ppt", ".pptx")]
        if not ppt_files:
            print(f"[{part_no_text}] 방금 저장된 PPT/PPTX를 찾지 못했습니다.")
            continue

        if patterns:
            for ppt_path in ppt_files:
                slides, images = find_checksum_in_ppt_and_export(ppt_path, patterns, save_dir)
                if slides:
                    print(f"[{part_no_text}] PPT '{ppt_path.name}'에서 체크섬 문자열 발견 → 슬라이드 {slides}")
                    if images:
                        for im in images:
                            print(f"  - 캡처 저장: {im}")
                        if await ask_yes_no(f"슬라이드 캡처 {len(images)}개를 지금 열까요? (Y/N): "):
                            for im in images:
                                ok = open_image_blocking(im)
                                if not ok:
                                    print(f"[view] 차단 모드로 열지 못했습니다: {im}")
                            await wait_enter("이미지 확인이 끝나면 Enter를 눌러 주세요 → 다음 단계로 진행합니다.")
                else:
                    print(f"[{part_no_text}] PPT '{ppt_path.name}'에서 체크섬 문자열을 찾지 못했습니다.")
