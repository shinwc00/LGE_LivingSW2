import os, sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# ── MCU & 규칙 테이블
MCU_ORDER = [
    "ABOV_512", "TOSHIBA_384", "TOSHIBA_512",
    "SIW_311", "SIW_611", "RX130_256",
    "TOSHIBA_383", "TOSHIBA_380", "PANA_M7",
]
CHECKSUM_OFFSET = dict(zip(
    MCU_ORDER,
    [524288, 393204, 524276, 131056, 262128, 204784, 131056, 262128, 262144]
))
HEX_BASE_CANDIDATES = [0xFFFC0000, 0x00800000, 0x00000000]

PART_SERIES_RULES = [
    (r"^SAA433498\d+", "TOSHIBA_380"),
    (r"^SAA445362\d+", "SIW_611"),
]

ROW_COLS_TO_READ = [
    "outData.partNo",
    "outData.attachFileName",
    "Checksum",
]

# ── 경로/환경
def _get_install_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent

def _compute_temp_dir() -> Path:
    base = _get_install_base_dir() / "NPDM"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        fallback = Path.home() / "Documents" / "NPDM"
        fallback.mkdir(parents=True, exist_ok=True)
        print(f"[warn] '{base}' 권한 문제 → '{fallback}' 사용")
        base = fallback
    return base.resolve()

TEMP_DIR = _compute_temp_dir()
STORAGE  = "storage_state.json"
CLEANUP_EXTS = [".hex", ".pptx", ".png"]

TARGET_URL = os.getenv("TARGET_URL")
LOGIN_ID   = os.getenv("LOGIN_ID")
PASSWORD   = os.getenv("PASSWORD")

# PPT 디버그 로그
DEBUG_PPT = True
