"""生成跨平台一致的 LF 行尾 SHA256SUMS 文件。

用法：
  python tools/make_checksums.py --out SHA256SUMS.txt file1 file2 ...

Windows 上用 Path.write_text 默认会写出 CRLF，导致 Linux / macOS 的
`sha256sum -c` 把行尾 `\r` 当作文件名的一部分而全部失败；本脚本显式写
UTF-8 + LF 字节，保证所有平台生成结果一致。
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_checksums(out: Path, files: list[Path]) -> None:
    lines: list[str] = []
    for path in sorted(files, key=lambda p: p.name):
        if not path.is_file():
            raise SystemExit(f"文件不存在：{path}")
        lines.append(f"{sha256(path)}  {path.name}")
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    if b"\r" in payload:
        raise SystemExit("内部错误：校验和内容不应包含 CR")
    out.write_bytes(payload)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="输出文件（例如 SHA256SUMS.txt）")
    ap.add_argument("files", nargs="+", help="要计算 SHA-256 的文件")
    args = ap.parse_args()
    out = Path(args.out)
    write_checksums(out, [Path(f) for f in args.files])
    print(f"已写入 LF 校验和：{out}（{len(args.files)} 条）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())