"""Windows 实机传输：scsiscan.sys 的 IOCTL_SCSISCAN_CMD。

公开逆向资料（flexdrum flextight-transport/src/windows.rs）确认：

* 设备路径 ``\\\\.\\ScannerN``，以 ``FILE_FLAG_OVERLAPPED`` 打开；
* ``IOCTL_SCSISCAN_CMD = 0x00190012``（``CTL_CODE(0x19, 4, METHOD_BUFFERED=0, FILE_ANY_ACCESS=0)``
  的等价写法 ``(0x19 << 16) | (4 << 2) | 2`` 源于 Win32 的 FILE_ANY_ACCESS=0 但缓冲方式在
  低位；实测值为 0x00190012）；
* ``SCSISCAN_CMD`` 在 x64 上 56 字节、x86 上 44 字节：
  ``u32 reserved1; u32 size; u32 srb_flags; u8 cdb_length, sense_length, reserved2, reserved3;
  u32 transfer_length; u8 cdb[16]; *mut u8 srb_status; *mut u8 sense_buffer``；
* ``CreateFileW`` 失败码 55/433/1167/1235 视为断开；121（SEM_TIMEOUT）视为超时。

本模块只在用户显式点击“检测实机”或调用 CLI 时使用；测试套件不依赖它。
"""

from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass
from typing import Any

from . import protocol as P
from .errors import CheckCondition, TransportDisconnected, TransportError, TransportTimeout

IOCTL_SCSISCAN_CMD = (0x19 << 16) | (0x004 << 2) | 2  # 0x00190012
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
OPEN_EXISTING = 3
FILE_FLAG_OVERLAPPED = 0x40000000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
ERROR_IO_PENDING = 997
ERROR_SEM_TIMEOUT = 121
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 0x102
SRB_FLAGS_DATA_IN = 0x40
SRB_FLAGS_DATA_OUT = 0x80
SRB_STATUS_SUCCESS = 0x01
SRB_STATUS_BUSY = 0x05
SRB_STATUS_DATA_OVERRUN = 0x12
DISCONNECT_ERRORS = {55, 433, 1167, 1235}  # ERROR_DEV_NOT_EXIST, ERROR_NO_SUCH_DEVICE,
#                                             ERROR_DEVICE_NOT_CONNECTED, ERROR_CONNECTION_INVALID
DEFAULT_SENSE_LEN = 32


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ctypes.c_void_p), ("InternalHigh", ctypes.c_void_p),
                ("Offset", ctypes.c_uint32), ("OffsetHigh", ctypes.c_uint32),
                ("hEvent", ctypes.c_void_p)]


class SCSISCAN_CMD(ctypes.Structure):
    _fields_ = [
        ("reserved1", ctypes.c_uint32),
        ("size", ctypes.c_uint32),
        ("srb_flags", ctypes.c_uint32),
        ("cdb_length", ctypes.c_uint8),
        ("sense_length", ctypes.c_uint8),
        ("reserved2", ctypes.c_uint8),
        ("reserved3", ctypes.c_uint8),
        ("transfer_length", ctypes.c_uint32),
        ("cdb", ctypes.c_uint8 * 16),
        ("srb_status", ctypes.POINTER(ctypes.c_uint8)),
        ("sense_buffer", ctypes.POINTER(ctypes.c_uint8)),
    ]


def struct_layout() -> dict[str, int]:
    is64 = ctypes.sizeof(ctypes.c_void_p) == 8
    return {"bits": 64 if is64 else 32, "size": ctypes.sizeof(SCSISCAN_CMD),
            "expected": 56 if is64 else 44,
            "cdb_offset": SCSISCAN_CMD.cdb.offset,
            "srb_status_offset": SCSISCAN_CMD.srb_status.offset,
            "sense_buffer_offset": SCSISCAN_CMD.sense_buffer.offset}


def platform_supported() -> bool:
    return sys.platform == "win32"


@dataclass
class ScsiResponse:
    data: bytes
    srb_status: int
    sense: bytes
    transferred: int = 0

    @property
    def ok(self) -> bool:
        return self.srb_status in (SRB_STATUS_SUCCESS, SRB_STATUS_DATA_OVERRUN)

    @property
    def busy(self) -> bool:
        return self.srb_status == SRB_STATUS_BUSY

    def sense_info(self) -> dict[str, Any]:
        return P.parse_sense(self.sense)


def _check_condition(resp: ScsiResponse) -> CheckCondition:
    info = P.parse_sense(resp.sense)
    return CheckCondition(info)


class WindowsScsiScanDevice:
    """对 ``\\\\.\\ScannerN`` 的同步封装（内部使用 overlapped I/O 与超时取消）。"""

    def __init__(self, path: str = r"\\.\Scanner0"):
        if not platform_supported():
            raise TransportError("scsiscan 实机传输仅支持 Windows")
        self.path = path
        self.handle: int | None = None
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._setup_prototypes()

    def _setup_prototypes(self) -> None:
        k = self.kernel32
        k.CreateFileW.restype = ctypes.c_void_p
        k.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32,
                                  ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32,
                                  ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_int
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.DeviceIoControl.restype = ctypes.c_int
        k.DeviceIoControl.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                      ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
        k.CreateEventW.restype = ctypes.c_void_p
        k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        k.WaitForSingleObject.restype = ctypes.c_uint32
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        k.GetOverlappedResult.restype = ctypes.c_int
        k.GetOverlappedResult.argtypes = [ctypes.c_void_p, ctypes.POINTER(OVERLAPPED),
                                          ctypes.POINTER(ctypes.c_uint32), ctypes.c_int]
        k.CancelIoEx.restype = ctypes.c_int
        k.CancelIoEx.argtypes = [ctypes.c_void_p, ctypes.POINTER(OVERLAPPED)]

    # -- 生命周期 ---------------------------------------------------------
    def open(self) -> None:
        if self.handle is not None:
            return
        h = self.kernel32.CreateFileW(self.path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ,
                                      None, OPEN_EXISTING, FILE_FLAG_OVERLAPPED, None)
        if h is None or h == INVALID_HANDLE_VALUE:
            err = ctypes.get_last_error()
            if err == 121:
                raise TransportTimeout(f"打开 {self.path} 超时（SEM_TIMEOUT）")
            if err in DISCONNECT_ERRORS:
                raise TransportDisconnected(f"无法打开 {self.path}（错误 {err}：设备不存在/未连接）")
            raise TransportError(f"CreateFileW({self.path}) 失败，错误 {err}")
        self.handle = int(h)

    def close(self) -> None:
        if self.handle is not None:
            self.kernel32.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self) -> "WindowsScsiScanDevice":
        self.open()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- 命令 -------------------------------------------------------------
    def execute(self, cdb: bytes, data_out: bytes | None = None, data_in_len: int = 0,
                timeout: float = 5.0) -> ScsiResponse:
        if not platform_supported():
            raise TransportError("scsiscan 实机传输仅支持 Windows")
        if self.handle is None:
            self.open()
        cdb = bytes(cdb)
        if not 6 <= len(cdb) <= 16:
            raise ValueError("CDB 长度必须为 6..16 字节")
        out = bytes(data_out) if data_out is not None else None
        transfer = len(out) if out is not None else int(data_in_len)
        if transfer > 0x400000:
            raise ValueError("单次传输过大（> 4 MB）")
        in_buf = ctypes.create_string_buffer(max(1, transfer))
        if out is not None and transfer:
            ctypes.memmove(in_buf, out, transfer)
        sense = (ctypes.c_uint8 * DEFAULT_SENSE_LEN)()
        srb_status = (ctypes.c_uint8 * 1)()
        cmd = SCSISCAN_CMD()
        cmd.reserved1 = 0
        cmd.size = ctypes.sizeof(SCSISCAN_CMD)
        cmd.srb_flags = SRB_FLAGS_DATA_OUT if out is not None else SRB_FLAGS_DATA_IN
        cmd.cdb_length = len(cdb)
        cmd.sense_length = DEFAULT_SENSE_LEN
        cmd.reserved2 = 0
        cmd.reserved3 = 0
        cmd.transfer_length = transfer
        for i, b in enumerate(cdb):
            cmd.cdb[i] = b
        cmd.srb_status = ctypes.cast(srb_status, ctypes.POINTER(ctypes.c_uint8))
        cmd.sense_buffer = ctypes.cast(sense, ctypes.POINTER(ctypes.c_uint8))

        event = self.kernel32.CreateEventW(None, 1, 0, None)
        if not event:
            raise TransportError("CreateEventW 失败")
        ov = OVERLAPPED()
        ov.hEvent = event
        returned = ctypes.c_uint32(0)
        ok = self.kernel32.DeviceIoControl(self.handle, IOCTL_SCSISCAN_CMD,
                                           ctypes.byref(cmd), ctypes.sizeof(cmd),
                                           in_buf, max(1, transfer), ctypes.byref(returned),
                                           ctypes.byref(ov))
        try:
            if not ok:
                err = ctypes.get_last_error()
                if err != ERROR_IO_PENDING:
                    if err == ERROR_SEM_TIMEOUT or err == 121:
                        raise TransportTimeout(f"DeviceIoControl 超时（错误 {err}）")
                    if err in DISCONNECT_ERRORS:
                        raise TransportDisconnected(f"扫描仪已断开（错误 {err}）")
                    raise TransportError(f"DeviceIoControl 失败，错误 {err}")
            wait = self.kernel32.WaitForSingleObject(event, int(max(0.01, timeout) * 1000))
            if wait != WAIT_OBJECT_0:
                self.kernel32.CancelIoEx(self.handle, ctypes.byref(ov))
                self.kernel32.GetOverlappedResult(self.handle, ctypes.byref(ov),
                                                  ctypes.byref(returned), 1)
                raise TransportTimeout(f"扫描仪命令超时（{timeout:.1f}s）")
            done = ctypes.c_uint32(0)
            if not self.kernel32.GetOverlappedResult(self.handle, ctypes.byref(ov),
                                                     ctypes.byref(done), 1):
                err = ctypes.get_last_error()
                if err == ERROR_SEM_TIMEOUT:
                    raise TransportTimeout("GetOverlappedResult 超时")
                raise TransportError(f"GetOverlappedResult 失败，错误 {err}")
            transferred = int(done.value)
            data = bytes(in_buf.raw[:max(0, min(transferred, transfer))]) if out is None else b""
            return ScsiResponse(data=data, srb_status=int(srb_status[0]),
                                sense=bytes(sense), transferred=transferred)
        finally:
            self.kernel32.CloseHandle(event)

    def execute_checked(self, cdb: bytes, data_out: bytes | None = None,
                        data_in_len: int = 0, timeout: float = 5.0) -> ScsiResponse:
        resp = self.execute(cdb, data_out=data_out, data_in_len=data_in_len, timeout=timeout)
        if not resp.ok:
            raise _check_condition(resp)
        return resp

    # -- 常用命令 ---------------------------------------------------------
    def inquiry(self, timeout: float = 3.0) -> dict[str, Any]:
        resp = self.execute(P.inquiry_cdb(), data_in_len=36, timeout=timeout)
        if not resp.ok:
            raise _check_condition(resp)
        return P.parse_inquiry(resp.data)

    def status(self, timeout: float = 2.0) -> dict[str, Any]:
        resp = self.execute(P.status_cdb(), data_in_len=2, timeout=timeout)
        if not resp.ok:
            raise _check_condition(resp)
        return P.parse_status(resp.data)


def enumerate_scanners(max_index: int = 8) -> list[dict[str, Any]]:
    """依次尝试 ``\\\\.\\Scanner0..N`` 发 INQUIRY；只返回有响应的设备。"""
    found: list[dict[str, Any]] = []
    if not platform_supported():
        return found
    for i in range(max_index):
        path = rf"\\.\Scanner{i}"
        try:
            dev = WindowsScsiScanDevice(path)
            with dev:
                info = dev.inquiry(timeout=2.0)
                found.append({"path": path, "index": i, **info,
                              "flextight": P.looks_like_flextight(info)})
        except (TransportError, CheckCondition):
            continue
    return found