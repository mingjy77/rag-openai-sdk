"""生成用于 Handoff 测试的简易医学示意图。"""

import struct
import zlib
from pathlib import Path


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def create_test_xray_png(path: Path, width: int = 256, height: int = 256) -> None:
    """生成灰度「伪 X 光」PNG，便于 vision_agent 测试。"""
    raw_rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            cx, cy = width // 2, height // 2
            dist = ((x - cx) ** 2 + (y - cy) ** 2) ** 0.5
            # 中心亮区模拟肺部，外圈较暗
            val = max(0, min(255, int(180 - dist * 0.6 + (x + y) % 8)))
            row.append(val)
        raw_rows.append(bytes(row))

    compressed = zlib.compress(b"".join(raw_rows), 9)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", ihdr)
    png += _chunk(b"IDAT", compressed)
    png += _chunk(b"IEND", b"")
    path.write_bytes(png)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "sample_xray.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    create_test_xray_png(out)
    print(f"created: {out} ({out.stat().st_size} bytes)")
