"""fcr 内部异常类型。"""


class FcrError(Exception):
    """所有可预期错误的基类（CLI 与 Web 层统一捕获）。"""


class FormatError(FcrError):
    """文件格式不符合预期。"""


class UnsupportedError(FcrError):
    """当前洁净室重写尚未支持的格式 / 特性。"""


class ProtocolError(FcrError):
    """扫描仪协议 / 固件校验错误。"""


class TransportError(FcrError):
    """SCSI 传输错误。"""


class TransportTimeout(TransportError):
    """命令超时。"""


class TransportDisconnected(TransportError):
    """设备断开。"""


class CheckCondition(TransportError):
    """SCSI CHECK CONDITION，附带 sense 数据。"""

    def __init__(self, sense: bytes, message: str | None = None):
        self.sense = sense
        super().__init__(message or f"CHECK CONDITION sense={sense.hex(' ')}")