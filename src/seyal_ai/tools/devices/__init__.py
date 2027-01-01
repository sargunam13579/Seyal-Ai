"""Seyal AI Cross-Device Tools Package."""

from seyal_ai.tools.devices.android_tools import (
    AndroidControlTool,
    AndroidListDevicesTool,
    AndroidScreenTool,
    get_android_tools,
)
from seyal_ai.tools.devices.device_tools import (
    ExecuteCrossDeviceCommandTool,
    HandoffTaskTool,
    ListDevicesTool,
    ManageDeviceAccessTool,
    TransferFileCrossDeviceTool,
)
from seyal_ai.tools.devices.device_tools import (
    get_device_tools as _get_base_device_tools,
)


def get_device_tools():
    """Return all cross-device and Android ADB tools."""
    return [*_get_base_device_tools(), *get_android_tools()]


__all__ = [
    "AndroidListDevicesTool",
    "AndroidControlTool",
    "AndroidScreenTool",
    "get_android_tools",
    "ListDevicesTool",
    "ExecuteCrossDeviceCommandTool",
    "TransferFileCrossDeviceTool",
    "HandoffTaskTool",
    "ManageDeviceAccessTool",
    "get_device_tools",
]
