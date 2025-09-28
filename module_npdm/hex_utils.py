import re
from pathlib import Path
from typing import Optional
from .config import CHECKSUM_OFFSET, HEX_BASE_CANDIDATES, PART_SERIES_RULES

def _load_hex_as_mem(path: Path) -> dict[int, int]:
    mem: dict[int, int] = {}
    upper_linear = 0
    have_linear  = False
    upper_segment = 0
    with open(path, "r", encoding="ascii", errors="ignore") as f:
        for raw in f:
            line = raw.strip()
            if not line or not line.startswith(":"):
                continue
            try:
                count = int(line[1:3], 16)
                addr  = int(line[3:7], 16)
                rtype = int(line[7:9], 16)
                data  = bytes.fromhex(line[9:9 + count*2])
            except Exception:
                continue
            if rtype == 0x00:
                base = ((upper_linear << 16) + addr) if have_linear else (upper_segment + addr)
                for i, b in enumerate(data):
                    mem[base + i] = b
            elif rtype == 0x01:
                break
            elif rtype == 0x02:
                upper_segment = int.from_bytes(data, "big") << 4
                have_linear = False
            elif rtype == 0x04:
                upper_linear = int.from_bytes(data, "big")
                have_linear = True
    return mem

def read_checksum_by_mcu_table(hex_path: Path, mcu_key: str) -> Optional[int]:
    off = CHECKSUM_OFFSET.get(mcu_key)
    if off is None:
        return None
    mem = _load_hex_as_mem(hex_path)
    for base in HEX_BASE_CANDIDATES:
        a_hi = base + (off - 1)
        a_lo = base + (off - 2)
        b_hi = mem.get(a_hi)
        b_lo = mem.get(a_lo)
        if b_hi is None or b_lo is None:
            continue
        return (b_hi << 8) | b_lo
    return None

def compute_calculated_checksum_from_hex(hex_path: Path, fill: int = 0xFF, mask: int = 0xFFFF) -> int:
    mem = _load_hex_as_mem(hex_path)
    if not mem:
        raise ValueError("HEX 메모리 맵이 비어 있습니다.")
    start = min(mem.keys()); end = max(mem.keys())
    total = 0
    for a in range(start, end + 1):
        total += mem.get(a, fill)
    return total & mask

def parse_checksum_text(s: str) -> Optional[int]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        if s.lower().startswith("0x"):
            return int(s, 16)
        return int(s, 10)
    except ValueError:
        m = re.search(r"([0-9A-Fa-f]+)h$", s)
        if m:
            return int(m.group(1), 16)
        return None

def build_checksum_patterns(val: str | int | None) -> list[str]:
    v = parse_checksum_text(str(val)) if not isinstance(val, int) else val
    if v is None:
        return []
    u = f"{v:04X}"
    return [f"0x{u}", f"0X{u}", u, f"{u}h", f"{u}H"]

def guess_mcu_from_partno(part_no: str) -> Optional[str]:
    for pat, mcu in PART_SERIES_RULES:
        if re.search(pat, part_no or "", flags=re.I):
            return mcu
    return None

def fmt4(v: int | None) -> str:
    return "N/A" if v is None else f"{int(v) & 0xFFFF:04X}"
