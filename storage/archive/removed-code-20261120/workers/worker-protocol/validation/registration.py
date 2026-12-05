"""Worker 消息纯函数校验：registration / heartbeat。

- 来源: 规范 §8.2

本模块只用标准库，模块级不发网络请求、不读环境变量、不连数据库、不读任何文件。
"""

from __future__ import annotations

REQUIRED_REGISTRATION = (
    "worker_version",
    "os",
    "cpu",
    "ram",
    "gpu",
    "vram",
    "driver",
    "runtime",
    "capabilities",
)

REQUIRED_HEARTBEAT = (
    "status",
    "load",
    "vram_used",
    "current_task",
    "disk_free",
)

# 规范 §8.2 允许的字段值类型（None 视为非法）。
_ALLOWED_VALUE_TYPES = (str, int, float, bool, dict, list)


def _as_mapping(payload):
    """把 payload 归一成 dict；不可归一返回 None。"""
    if isinstance(payload, dict):
        return payload
    return None


def _validate(payload, required, message_name):
    """按 required 校验 payload，返回 (ok, errors)。"""
    errors = []
    mapping = _as_mapping(payload)
    if mapping is None:
        errors.append("%s: payload 必须是 dict，实际类型 %s" % (message_name, type(payload).__name__))
        return False, errors

    for field in required:
        if field not in mapping:
            errors.append("%s: 缺少必填字段 %r" % (message_name, field))

    for field in mapping:
        if field not in required:
            errors.append("%s: 出现未列字段 %r" % (message_name, field))

    for field in required:
        if field not in mapping:
            continue
        value = mapping[field]
        if value is None:
            errors.append("%s: 字段 %r 的值不得为 None" % (message_name, field))
        elif not isinstance(value, _ALLOWED_VALUE_TYPES):
            errors.append(
                "%s: 字段 %r 的值类型非法 %s" % (message_name, field, type(value).__name__)
            )

    if errors:
        return False, errors
    return True, []


def validate_registration(payload: dict) -> tuple[bool, list[str]]:
    """校验 registration 消息：九个必填字段、无穷余字段、值类型合法。"""
    return _validate(payload, REQUIRED_REGISTRATION, "registration")


def validate_heartbeat(payload: dict) -> tuple[bool, list[str]]:
    """校验 heartbeat 消息：五个必填字段、无穷余字段、值类型合法。"""
    return _validate(payload, REQUIRED_HEARTBEAT, "heartbeat")
