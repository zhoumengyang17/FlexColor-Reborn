"""848 固件校验与 DownloadP8000Firmware 分块计划。

848 每次上电由主机重新加载：

* OS code：``oscode.bin``（131,072 B，内含 ``Flextight 848    R185``）；
* 主 FPGA：``p3main.bit``（首字节版本 10，设计名 ``p3main.ncd`` / 器件 ``2s100fg256``）；
* CCD FPGA：``p3ccd.bit``（首字节版本 3，设计名 ``x3-ccd.ncd`` / 器件 ``2s50tq144``）；
* 辅助加载器：``osloader.bin``（8,192 B）。

FPGA 文件采用本机实测的 Xilinx 变体：首字节是 FlexColor 的版本号，第二字节 0x09，
然后是 ``0F F0`` 同步头与标准 Xilinx 字段 ``a``（设计名）…``e``（比特流长度），
随后是 ``FF FF FF FF`` 同步字。下载前去掉同步字之前的 Xilinx 头。

下载协议：WRITE(10) 先向目标 id-1 发 8 字节头 ``[len LE32][字节和 LE32]``，
再以 0x1000 分块向目标 id 写；目标编号 6=OS code、2=主 FPGA、4=CCD FPGA，
对应缓冲对 5/6、1/2、3/4。完成后发 D0 重启并等待约 25 秒。
"""

from __future__ import annotations

import hashlib
import os
import re
import struct
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import protocol as P

FIRMWARE_848 = {"os": "oscode.bin", "main_fpga": "p3main.bit", "ccd_fpga": "p3ccd.bit",
                "osloader": "osloader.bin"}
TARGET_IDS = {"os": 6, "main_fpga": 2, "ccd_fpga": 4}
BUFFER_PAIRS = {"os": (5, 6), "main_fpga": (1, 2), "ccd_fpga": (3, 4)}
CHUNK_SIZE = 0x1000
REBOOT_WAIT_SECONDS = 25.0


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def find_sync(data: bytes) -> int:
    return data.find(b"\xff\xff\xff\xff")


def strip_xilinx_header(data: bytes) -> bytes:
    """DownloadFPGA：从 ``FF FF FF FF`` 同步字开始取比特流。"""
    i = find_sync(data)
    return data[i:] if i >= 0 else data


def parse_xilinx_bit(data: bytes) -> dict[str, Any]:
    """解析 848 的 Xilinx 比特流变体（首字节为版本号）。"""
    out: dict[str, Any] = {
        "version": data[0] if data else None,
        "marker": data[1] if len(data) > 1 else None,
        "fields": {}, "sync_offset": None, "payload_len": 0, "declared_length": None,
        "errors": [],
    }
    if len(data) < 24:
        out["errors"].append("文件过短，不是 Xilinx 比特流")
        return out
    if data[2:10] != bytes.fromhex("0ff00ff00ff00ff0"):
        out["errors"].append("缺少 0F F0 ×4 同步头（可能不是 848 的 P3 比特流）")
    pos = data.find(b"\x00\x00\x01a")
    if pos < 0:
        pos = data.find(b"\x00\x01a")
    if pos >= 0:
        pos += 3
        guard = 0
        while pos + 3 <= len(data) and guard < 16:
            guard += 1
            tag = chr(data[pos])
            if tag not in "abcde":
                break
            n = struct.unpack(">H", data[pos + 1:pos + 3])[0]
            if n > 512 or pos + 3 + n > len(data):
                out["errors"].append(f"字段 {tag} 长度异常（{n}）")
                break
            val = data[pos + 3:pos + 3 + n]
            pos += 3 + n
            if tag == "e" and len(val) == 4:
                out["declared_length"] = struct.unpack(">I", val)[0]
                out["fields"]["e"] = out["declared_length"]
            else:
                out["fields"][tag] = val.decode("ascii", "replace").rstrip("\x00") if tag != "e" else val.hex()
            if tag == "e":
                break
    else:
        out["errors"].append("未找到 Xilinx 字段（a/b/c/d/e）")
    sync = find_sync(data)
    out["sync_offset"] = sync
    if sync < 0:
        out["errors"].append("未找到 FF FF FF FF 同步字")
    else:
        out["payload_len"] = len(data) - sync
        if out["declared_length"] is not None and out["declared_length"] != out["payload_len"]:
            out["errors"].append(
                f"声明长度 {out['declared_length']} 与实际比特流 {out['payload_len']} 不一致")
    f = out["fields"]
    out["design"] = f.get("a", "")
    out["part"] = f.get("b", "")
    out["date"] = f.get("c", "")
    out["time"] = f.get("d", "")
    return out


def parse_oscode(data: bytes) -> dict[str, Any]:
    """识别 oscode.bin 内的 848 型号名与修订号（如 R185）。"""
    out: dict[str, Any] = {"revision": None, "models": [], "errors": []}
    try:
        text = data.decode("latin-1")
    except Exception:
        text = ""
    m = re.search(r"Flextight\s+848\s*\x00\s*(R\d{3})", text)
    if not m:
        m = re.search(r"Flextight 848\s+(R\d{3})", text)
    if m:
        out["revision"] = m.group(1)
    else:
        out["errors"].append("未找到 Flextight 848 的修订号（如 R185）")
    for mm in re.finditer(r"Flextight\s+(848|2848|646|949|X1|X5|343|RF)\s{2,}", text):
        name = mm.group(1)
        if name not in out["models"]:
            out["models"].append(name)
    if not out["models"] and "Flextight" not in text:
        out["errors"].append("文件内未出现 Flextight 字符串")
    return out


@dataclass
class FirmwareFileInfo:
    role: str
    filename: str
    path: str
    size: int
    sha256: str
    ok: bool
    issues: list[str] = field(default_factory=list)
    version: int | None = None
    fields: dict[str, Any] = field(default_factory=dict)
    details: dict[str, Any] = field(default_factory=dict)


def inspect_firmware_file(path: str | Path, role: str | None = None) -> FirmwareFileInfo:
    path = Path(path)
    data = path.read_bytes()
    name = path.name.lower()
    if role is None:
        for r, fn in FIRMWARE_848.items():
            if name == fn:
                role = r
                break
        if role is None:
            role = "unknown"
    issues: list[str] = []
    info = FirmwareFileInfo(role=role, filename=path.name, path=str(path), size=len(data),
                            sha256=sha256_hex(data), ok=True)
    if role == "os":
        details = parse_oscode(data)
        info.details = details
        issues += details["errors"]
        info.version = details.get("revision")
        if len(data) != 131072:
            issues.append(f"大小 {len(data)} B，与 848 预期 131,072 B 不符")
        if not any(m == "848" for m in details.get("models", [])):
            if "848" not in " ".join(details.get("models", [])):
                issues.append("OS code 内未列出 848 型号")
    elif role in ("main_fpga", "ccd_fpga"):
        details = parse_xilinx_bit(data)
        info.details = details
        issues += details["errors"]
        info.version = details.get("version")
        info.fields = details.get("fields", {})
        if role == "main_fpga":
            if details.get("version") != 10:
                issues.append(f"主 FPGA 版本 {details.get('version')}，期望 10")
            if details.get("design") != "p3main.ncd":
                issues.append(f"设计名 {details.get('design')!r}，期望 'p3main.ncd'")
            if details.get("part") != "2s100fg256":
                issues.append(f"器件 {details.get('part')!r}，期望 '2s100fg256'")
            if len(data) != 97724:
                issues.append(f"大小 {len(data)} B，与 848 的 p3main.bit 预期 97,724 B 不符")
        else:
            if details.get("version") != 3:
                issues.append(f"CCD FPGA 版本 {details.get('version')}，期望 3")
            if details.get("design") != "x3-ccd.ncd":
                issues.append(f"设计名 {details.get('design')!r}，期望 'x3-ccd.ncd'")
            if details.get("part") != "2s50tq144":
                issues.append(f"器件 {details.get('part')!r}，期望 '2s50tq144'")
            if len(data) != 69971:
                issues.append(f"大小 {len(data)} B，与 848 的 p3ccd.bit 预期 69,971 B 不符")
    elif role == "osloader":
        if len(data) != 8192:
            issues.append(f"大小 {len(data)} B，与 osloader.bin 预期 8,192 B 不符")
        if data[:2] != b"\xfa\xfc":
            issues.append("首字节不是 FA FC（不是 x86 加载器）")
    else:
        issues.append("未识别的固件角色")
    info.issues = issues
    info.ok = not issues
    return info


def _index_dir(directory: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    try:
        for p in directory.iterdir():
            if p.is_file():
                found.setdefault(p.name.lower(), p)
    except OSError:
        return found
    return found


def find_firmware_dir(root: str | Path | None = None) -> Path | None:
    """寻找已解包的 848 固件目录（不随仓库分发任何哈苏固件）。"""
    candidates: list[Path] = []
    env = os.environ.get("FCR_FIRMWARE_DIR")
    if env:
        candidates.append(Path(env))
    if root is not None:
        root = Path(root)
        candidates += [root / "firmware" / "848", root / "firmware", root / "assets" / "firmware"]
    for cand in candidates:
        idx = _index_dir(cand) if cand.is_dir() else {}
        if "oscode.bin" in idx and "p3main.bit" in idx:
            return cand
    return None


def validate_firmware_dir(directory: str | Path) -> dict[str, Any]:
    directory = Path(directory)
    idx = _index_dir(directory)
    files: list[FirmwareFileInfo] = []
    issues: list[str] = []
    for role, fname in FIRMWARE_848.items():
        p = idx.get(fname.lower())
        if p is None:
            issues.append(f"缺少 {fname}")
            continue
        info = inspect_firmware_file(p, role)
        files.append(info)
        for it in info.issues:
            issues.append(f"{info.filename}: {it}")
    by_role = {f.role: f for f in files}
    os_ok = by_role.get("os") is not None and by_role["os"].ok
    main_ok = by_role.get("main_fpga") is not None and by_role["main_fpga"].ok
    ccd_ok = by_role.get("ccd_fpga") is not None and by_role["ccd_fpga"].ok
    os_info = by_role.get("os")
    main_info = by_role.get("main_fpga")
    ccd_info = by_role.get("ccd_fpga")
    summary: dict[str, Any] = {
        "dir": str(directory),
        "found": len(files),
        "expected": len(FIRMWARE_848),
        "ok": len(issues) == 0,
        "roles_ready_848": bool(os_ok and main_ok and ccd_ok),
        "issues": issues,
        "files": [asdict(f) for f in files],
        "summary": {
            "os_revision": os_info.version if os_info else None,
            "main_fpga_version": main_info.version if main_info else None,
            "ccd_fpga_version": ccd_info.version if ccd_info else None,
        },
    }
    return summary


# ---------------------------------------------------------------------------
# 下载计划（DownloadP8000Firmware）
# ---------------------------------------------------------------------------

def firmware_header(payload: bytes) -> bytes:
    """8 字节头：长度 LE32 + 字节和 LE32。"""
    return struct.pack("<II", len(payload) & 0xFFFFFFFF, sum(payload) & 0xFFFFFFFF)


def plan_firmware_download(role: str, data: bytes, chunk_size: int = CHUNK_SIZE) -> dict[str, Any]:
    """返回 WRITE(10) 计划：8 字节头 → 目标 id-1，分块 → 目标 id。"""
    if role not in TARGET_IDS:
        raise ValueError(f"未知固件角色: {role}")
    target = TARGET_IDS[role]
    payload = strip_xilinx_header(data) if role in ("main_fpga", "ccd_fpga") else bytes(data)
    head = firmware_header(payload)
    chunks = []
    for i in range(0, len(payload), chunk_size):
        piece = payload[i:i + chunk_size]
        chunks.append({
            "index": len(chunks), "addr": target, "offset": i, "len": len(piece),
            "checksum": sum(piece) & 0xFFFFFFFF,
            "cdb": P.write10_cdb(target, len(piece)).hex(" "),
        })
    return {
        "role": role, "target": target, "buffer_pair": BUFFER_PAIRS[role],
        "payload_len": len(payload), "total_bytes": len(payload),
        "header": {"addr": target - 1, "data": head.hex(" "),
                   "cdb": P.write10_cdb(target - 1, len(head)).hex(" ")},
        "chunk_size": chunk_size, "chunk_count": len(chunks), "chunks": chunks,
        "reboot_cdb": P.reboot_cdb().hex(" "), "reboot_wait_s": REBOOT_WAIT_SECONDS,
    }


def build_download_plan_from_dir(directory: str | Path) -> dict[str, Any]:
    """为已验证的目录生成 OS / 主 FPGA / CCD FPGA 三份下载计划（不执行）。"""
    directory = Path(directory)
    idx = _index_dir(directory)
    codes = {"os": idx.get("oscode.bin"), "main_fpga": idx.get("p3main.bit"),
             "ccd_fpga": idx.get("p3ccd.bit")}
    plans: dict[str, Any] = {}
    for role, p in codes.items():
        if p is None:
            continue
        plan = plan_firmware_download(role, p.read_bytes())
        plans[role] = {k: v for k, v in plan.items() if k != "chunks"} | {
            "first_chunk_cdb": plan["chunks"][0]["cdb"] if plan["chunks"] else ""}
    return plans