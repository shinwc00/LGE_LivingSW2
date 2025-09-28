import asyncio, os, re, time
from pathlib import Path
from playwright.async_api import async_playwright

from module_npdm.config import (
    STORAGE, TEMP_DIR, CLEANUP_EXTS, ROW_COLS_TO_READ,
)
from module_npdm.auth import ensure_login_and_save_session
from module_npdm.ui_utils import copy_to_clipboard, ask_yes_no, wait_enter
from module_npdm.fs_utils import list_new_files_since, find_files_by_ext, cleanup_files
from module_npdm.grid_utils import resolve_colid, read_row_values, _get_row_cell_by_colid, download_ppt_docs_from_below_rows
from module_npdm.hex_utils import (
    guess_mcu_from_partno, parse_checksum_text, compute_calculated_checksum_from_hex,
    read_checksum_by_mcu_table, fmt4
)

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
            slow_mo=100
        )
        context = await browser.new_context(
            accept_downloads=True,
            storage_state=STORAGE if os.path.exists(STORAGE) else None
        )
        page = await context.new_page()

        # 로그인
        await ensure_login_and_save_session(page)
        await context.storage_state(path=STORAGE)

        # ECO 검색
        # ECO_NO = "SAGP800267"   # 필요시 입력값으로 교체 가능
        ECO_NO = input("ECO No.를 입력해주세요: ")
        await page.locator('input[name="names"]').fill(ECO_NO)
        await page.get_by_role("main").get_by_role("button", name="Search").click()

        # 팝업 오픈
        async with page.expect_popup() as pop_info:
            await page.get_by_role("gridcell", name=ECO_NO).dblclick()
        page_B = await pop_info.value
        await page_B.bring_to_front()

        # SW Files 탭
        await page_B.locator('div[title="SW Files"][data-type="Command"]').click()
        await page_B.locator('.ag-cell[col-id="outData.attachFileName"]').first.wait_for(
            state="attached", timeout=15000
        )
        await page_B.wait_for_function("""
        () => {
          const n = document.querySelectorAll('.ag-center-cols-container .ag-row').length;
          const now = performance.now();
          if (window.__rowN !== n) { window.__rowN = n; window.__rowTs = now; return false; }
          return (now - (window.__rowTs || 0)) > 500;
        }
        """, timeout=20000)

        # 대상 PartNo
        rgx = re.compile(r"SAA4\d{7}", re.I)
        potential_part_no = page_B.locator('.ag-cell[col-id="outData.partNo"]').filter(has_text=rgx)
        count_part_no = await potential_part_no.count()
        print("number of the part no:", count_part_no)

        # 안내 및 경로 복사
        print("\n" + "=" * 66)
        print(" Save As 경로 (아래 위치에 저장하세요)")
        print(f"{TEMP_DIR}")
        await asyncio.sleep(0.5)
        copied0 = copy_to_clipboard(str(TEMP_DIR))

        # (선택) Windows면 검증
        try:
            from module_npdm.ui_utils import verify_clipboard_windows
            got = verify_clipboard_windows()
            if got and str(TEMP_DIR) not in got:
                print(f"  WARN) 클립보드 읽힘: {got[:80]} ... (일부 환경에서 지연/간섭 가능)")
        except Exception:
            pass

        print(f"  INFO) 경로를 클립보드에 {'복사했습니다.' if copied0 else '복사하지 못했습니다. 수동 복사해 주세요.'}")
        print("=" * 66 + "\n")

        # 열 라벨 → col-id 캐시 준비
        _ = await resolve_colid(page_B, "outData.attachFileName")

        for i in range(count_part_no):
            cell_part_no = potential_part_no.nth(i)
            part_no_text = (await cell_part_no.inner_text()).strip()

            # 현재 행 key
            left_row = cell_part_no.locator('xpath=ancestor::*[contains(@class,"ag-row")][1]')
            row_key = None
            for attr in ("row-id", "row-index", "aria-rowindex"):
                val = await left_row.get_attribute(attr)
                if val:
                    row_key = (attr, val); break
            if row_key is None:
                await left_row.scroll_into_view_if_needed()
                for attr in ("row-id", "row-index", "aria-rowindex"):
                    val = await left_row.get_attribute(attr)
                    if val:
                        row_key = (attr, val); break
            key, val = row_key

            center_row = page_B.locator(f'.ag-center-cols-container .ag-row[{key}="{val}"]').first
            await center_row.wait_for(state="attached", timeout=5000)

            # 파일명 셀
            fn_col = await resolve_colid(page_B, "outData.attachFileName")
            file_cell = center_row.locator(f'.ag-cell[col-id="{fn_col}"]')
            if await file_cell.count() == 0:
                right_row = page_B.locator(f'.ag-pinned-right-cols-container .ag-row[{key}="{val}"]').first
                if await right_row.count() > 0:
                    file_cell = right_row.locator(f'.ag-cell[col-id="{fn_col}"]')
            await file_cell.scroll_into_view_if_needed()

            # 같은 행 값들(Checksum 포함)
            row_values = await read_row_values(page_B, row_key, ROW_COLS_TO_READ)
            checksum_val = row_values.get("Checksum", "")
            print(f"[{part_no_text}] Checksum: {checksum_val}")

            file_name_text = (await file_cell.inner_text()).strip()
            if not file_name_text.lower().endswith(".hex"):
                print(f"[SKIP] not .hex → {file_name_text}")
                continue

            link = file_cell.locator("a").first
            target = link if await link.count() > 0 else file_cell

            # Save As 트리거
            print(f"[{part_no_text}] 경로 복사됨 → {TEMP_DIR}")
            await target.scroll_into_view_if_needed()
            await asyncio.sleep(0.2)
            started_at = time.time()
            await target.dblclick()

            await wait_enter(f"[{part_no_text}] 저장 완료 후 Enter → 다음 항목 진행")

            new_files = list_new_files_since(TEMP_DIR, since_ts=started_at - 1.0)
            if not new_files:
                print(f"[{part_no_text}] 새 파일 탐지 없음.")
                continue

            # HEX 선택
            hex_candidates = [p for p in new_files if p.suffix.lower() == ".hex"]
            hex_path = max(hex_candidates, key=lambda p: p.stat().st_mtime) if hex_candidates else None

            grid_chk_val = parse_checksum_text(checksum_val) if 'checksum_val' in locals() else None

            if not hex_path:
                print(f"[{part_no_text}] HEX 파일을 찾지 못해 비교 생략.")
            else:
                mcu_key = guess_mcu_from_partno(part_no_text)
                file_chk_val = None
                calc_chk_val = None

                if mcu_key:
                    try:
                        file_chk_val = read_checksum_by_mcu_table(hex_path, mcu_key)
                    except Exception as e:
                        print(f"[{part_no_text}] HEX 읽기 실패(MCU={mcu_key}): {e}")
                try:
                    calc_chk_val = compute_calculated_checksum_from_hex(hex_path)
                except Exception as e:
                    print(f"[{part_no_text}] 총합 계산 실패: {e}")

                is_ok = (
                    (calc_chk_val is not None) and
                    (file_chk_val is not None) and
                    (grid_chk_val is not None) and
                    ((int(calc_chk_val) & 0xFFFF) == (int(file_chk_val) & 0xFFFF) == (int(grid_chk_val) & 0xFFFF))
                )

                print(f"[P/No.] {part_no_text}")
                print(f"계산체크섬: {fmt4(calc_chk_val)}")
                print(f"기입체크섬: {fmt4(file_chk_val)}")
                print(f"시스템체크섬: {fmt4(grid_chk_val)}")
                print(f"전체 일치여부: {'OK' if is_ok else 'NG'}")

            # 바로 아래 행들에서 PPT/PPTX 다운로드 & 검색/캡처
            await download_ppt_docs_from_below_rows(page_B, center_row, part_no_text, TEMP_DIR, grid_chk_val)

        await context.close()
        await browser.close()

        # 마무리 삭제 여부
        candidates = find_files_by_ext(TEMP_DIR, CLEANUP_EXTS)
        if not candidates:
            print("[cleanup] 삭제 대상 파일 없음."); return
        print("\n[cleanup] 삭제 대상:")
        for p in candidates[:30]:
            print("  -", p.name)
        if len(candidates) > 30:
            print(f"  ... 외 {len(candidates) - 30}개")
        if await ask_yes_no(f"\n이 {len(candidates)}개 파일을 삭제할까요? (Y/N): "):
            removed = cleanup_files(TEMP_DIR, CLEANUP_EXTS)
            print(f"[cleanup] 삭제 완료: {removed}개 파일")
        else:
            print("[cleanup] 삭제 건너뜀 (파일 유지).")

if __name__ == "__main__":
    asyncio.run(main())

# if __name__ == "__main__":
#     ok = copy_to_clipboard(str(TEMP_DIR))
#     print("clipboard:", "OK" if ok else "FAIL")