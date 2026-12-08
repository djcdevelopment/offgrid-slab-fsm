"""128-byte binary seqlock state slab (`RVSLAB01`) for lock-free Pi/Windows IPC."""

from __future__ import annotations

import mmap
import os
import struct
import tempfile
import time
import zlib
from pathlib import Path
from typing import Any

from .fsm import CommsState, DroneGateState, LoadBusState, PerimeterState, PowerState

SLAB_MAGIC = b"RVSLAB01"
SLAB_SIZE = 128
SLAB_FMT = "<8sIHHQIHBBBBBBffffff64sI"
assert struct.calcsize(SLAB_FMT) == SLAB_SIZE


class SlabReadError(RuntimeError):
    """Fail-closed error raised on corrupt, torn, or expired RVSLAB01 reads."""


def default_slab_path(name: str = "rv-offgrid-state.slab") -> Path:
    """Use /dev/shm on Linux/Pi when present, else OS temp dir (Windows 10 safe)."""
    shm = Path("/dev/shm")
    return (shm / name) if shm.is_dir() else (Path(tempfile.gettempdir()) / name)


def write_slab(path: str | Path, record: dict[str, Any], now_ns: int | None = None) -> int:
    """Write a 128-byte seqlock + CRC32 RVSLAB01 state record atomically."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    o_bin = getattr(os, "O_BINARY", 0)
    fd = os.open(str(p), os.O_RDWR | os.O_CREAT | o_bin, 0o644)
    try:
        if os.fstat(fd).st_size != SLAB_SIZE:
            os.ftruncate(fd, SLAB_SIZE)
        with mmap.mmap(fd, SLAB_SIZE) as mm:
            cur_magic = mm[0:8]
            cur_seq = struct.unpack("<I", mm[8:12])[0] if cur_magic == SLAB_MAGIC else 0
            base = cur_seq if cur_seq % 2 == 0 else cur_seq + 1
            mm[0:8] = SLAB_MAGIC
            mm[8:12] = struct.pack("<I", base + 1)
            even_seq = base + 2
            ts_ns = time.monotonic_ns() if now_ns is None else int(now_ns)
            body = struct.pack(
                SLAB_FMT[:-1],
                SLAB_MAGIC,
                even_seq,
                1,
                int(record.get("flags", 0)),
                ts_ns,
                int(record.get("ttl_ms", 15000)),
                int(record.get("relay_mask", 0)) & 0xFFFF,
                int(record.get("power_idx", 0)),
                int(record.get("comms_idx", 0)),
                int(record.get("perimeter_idx", 0)),
                int(record.get("load_bus_idx", 0)),
                int(record.get("drone_gate_idx", 0)),
                0,
                float(record.get("battery_v", 0.0)),
                float(record.get("solar_w", 0.0)),
                float(record.get("load_w", 0.0)),
                float(record.get("wind_kt", 0.0)),
                float(record.get("temp_c", 0.0)),
                float(record.get("cliff_prob", 0.0)),
                b"\x00" * 64,
            )
            crc = zlib.crc32(body) & 0xFFFFFFFF
            mm[12:128] = body[12:] + struct.pack("<I", crc)
            mm[8:12] = struct.pack("<I", even_seq)
            return even_seq
    finally:
        os.close(fd)


def read_slab(path: str | Path, now_ns: int | None = None, max_retries: int = 4) -> dict[str, Any]:
    """Read-only seqlock RVSLAB01 reader failing closed on magic, CRC, odd seq, or TTL."""
    o_bin = getattr(os, "O_BINARY", 0)
    fd = os.open(str(path), os.O_RDONLY | o_bin)
    try:
        if os.fstat(fd).st_size != SLAB_SIZE:
            raise SlabReadError("BAD_SIZE")
        with mmap.mmap(fd, SLAB_SIZE, access=mmap.ACCESS_READ) as mm:
            raw: bytes | None = None
            for _ in range(max_retries):
                s1 = struct.unpack("<I", mm[8:12])[0]
                if s1 & 1:
                    continue
                buf = bytes(mm[0:SLAB_SIZE])
                s2 = struct.unpack("<I", mm[8:12])[0]
                if s1 == s2 and (s2 & 1) == 0:
                    raw = buf
                    break
            if raw is None:
                raise SlabReadError("TORN_OR_ODD_SEQ")
    finally:
        os.close(fd)
    fields = struct.unpack(SLAB_FMT, raw)
    if fields[0] != SLAB_MAGIC:
        raise SlabReadError("BAD_MAGIC")
    if (zlib.crc32(raw[:124]) & 0xFFFFFFFF) != fields[20]:
        raise SlabReadError("BAD_CRC32")
    now = time.monotonic_ns() if now_ns is None else int(now_ns)
    age_ms = (now - fields[4]) / 1_000_000.0
    if fields[5] == 0 or age_ms < 0.0 or age_ms > float(fields[5]):
        raise SlabReadError("TTL_EXPIRED")
    enums = (list(PowerState), list(CommsState), list(PerimeterState), list(LoadBusState), list(DroneGateState))
    if any(fields[7 + i] >= len(enums[i]) for i in range(5)):
        raise SlabReadError("BAD_ENUM_INDEX")
    return {
        "seq": fields[1], "version": fields[2], "flags": fields[3], "ts_ns": fields[4], "ttl_ms": fields[5],
        "age_ms": round(age_ms, 3), "relay_mask": fields[6],
        "power": enums[0][fields[7]].value, "comms": enums[1][fields[8]].value,
        "perimeter": enums[2][fields[9]].value, "load_bus": enums[3][fields[10]].value,
        "drone_gate": enums[4][fields[11]].value,
        "battery_v": round(fields[13], 3), "solar_w": round(fields[14], 2), "load_w": round(fields[15], 2),
        "wind_kt": round(fields[16], 2), "temp_c": round(fields[17], 2), "cliff_prob": round(fields[18], 4),
    }
