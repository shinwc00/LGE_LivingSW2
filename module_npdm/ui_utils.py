import platform, subprocess, shutil, sys
from pathlib import Path
import asyncio
# ─────────────────────────────────────────────────────────
# Robust clipboard copy (Windows/macOS/Linux)
# ─────────────────────────────────────────────────────────
def _win_clipboard_ctypes(text: str) -> bool:
    """WinAPI (ctypes) 로 직접 클립보드에 유니코드 텍스트 넣기."""
    try:
        import ctypes
        from ctypes import wintypes

        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002

        user32 = ctypes.WinDLL('user32', use_last_error=True)
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

        # 준비
        if not user32.OpenClipboard(None):
            return False
        try:
            if not user32.EmptyClipboard():
                return False

            # 유니코드 널 종료 포함한 버퍼 만들기
            data = text + '\x00'
            data_bytes = data.encode('utf-16le')
            hglob = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data_bytes))
            if not hglob:
                return False
            locked = kernel32.GlobalLock(hglob)
            if not locked:
                kernel32.GlobalFree(hglob)
                return False

            ctypes.memmove(locked, data_bytes, len(data_bytes))
            kernel32.GlobalUnlock(hglob)

            if not user32.SetClipboardData(CF_UNICODETEXT, hglob):
                kernel32.GlobalFree(hglob)
                return False
            # 소유권이 클립보드로 넘어가므로 여기서 hglob free 하지 않음
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False

def copy_to_clipboard(text: str) -> bool:
    """
    OS별로 가장 신뢰도 높은 순서로 시도:
    - Windows: WinAPI(ctypes) → pywin32 → PowerShell Set-Clipboard → clip.exe
    - macOS: pbcopy → osascript
    - Linux: wl-copy(wayland) → xclip → xsel
    """
    try:
        sysname = platform.system()

        if sysname == "Windows":
            # 1) WinAPI (가장 안정적, 정책 영향 적음)
            if _win_clipboard_ctypes(text):
                return True

            # 2) pywin32
            try:
                import win32clipboard  # type: ignore
                import win32con        # type: ignore
                win32clipboard.OpenClipboard()
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
                win32clipboard.CloseClipboard()
                return True
            except Exception:
                pass

            # 3) PowerShell Set-Clipboard (정책/세션에 따라 실패 가능)
            try:
                ps = [
                    "powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
                    "-Command", "Set-Clipboard -Value ([Console]::In.ReadToEnd())"
                ]
                subprocess.run(ps, input=text, text=True, check=True, timeout=5)
                return True
            except Exception:
                pass

            # 4) clip.exe (유니코드도 잘 동작)
            try:
                subprocess.run(["cmd", "/c", "clip"], input=text, text=True, check=True, timeout=5)
                return True
            except Exception:
                pass

            return False


        elif sysname == "Darwin":
            # 1) pbcopy 시도
            try:
                subprocess.run(["pbcopy"], input=text, text=True, check=True, timeout=5)
                return True
            except Exception:
                pass
            # 2) osascript 대체 (이스케이프는 별도 변수로 처리해 파서 오류 방지)
            try:
                escaped = text.replace("\\", "\\\\").replace('"', '\\"')
                osa_script = f'set the clipboard to "{escaped}"'
                subprocess.run(["osascript", "-e", osa_script], check=True, timeout=5)
                return True
            except Exception:

                pass

            return False

        else:
            # Linux/BSD
            try:
                # Wayland 환경
                if shutil.which("wl-copy"):
                    subprocess.run(["wl-copy"], input=text, text=True, check=True, timeout=5)
                    return True
            except Exception:
                pass
            try:
                if shutil.which("xclip"):
                    subprocess.run(["xclip", "-selection", "clipboard"], input=text, text=True, check=True, timeout=5)
                    return True
            except Exception:
                pass
            try:
                if shutil.which("xsel"):
                    subprocess.run(["xsel", "--clipboard", "--input"], input=text, text=True, check=True, timeout=5)
                    return True
            except Exception:
                pass
            return False

    except Exception:
        return False


def open_image_blocking(path: Path) -> bool:
    try:
        sysname = platform.system()
        if sysname == "Windows":
            paint = shutil.which("mspaint.exe")
            if paint:
                proc = subprocess.Popen([paint, str(path)])
                proc.wait()
                return True
            cmd = f'start "" /WAIT "{str(path)}"'
            subprocess.run(["cmd", "/c", cmd], check=False)
            return True
        elif sysname == "Darwin":
            subprocess.run(["open", "-W", str(path)], check=False)
            return True
        else:
            subprocess.Popen(["xdg-open", str(path)])
            return True
    except Exception as e:
        print(f"[view] 이미지 열기 실패: {e}")
        return False

async def ask_yes_no(prompt_msg: str) -> bool:
    loop = asyncio.get_running_loop()
    def _ask():
        try:
            return input(prompt_msg).strip()
        except EOFError:
            return ""
    ans = await loop.run_in_executor(None, _ask)
    return ans.lower() in ("y", "yes", "Y", "ㅛ")  # ㅛ는 한영 오타 방지

async def wait_enter(prompt_msg: str = "저장 완료 후 Enter"):
    loop = asyncio.get_running_loop()
    print(prompt_msg, flush=True)
    await loop.run_in_executor(None, sys.stdin.readline)
    return "ENTER"
