"""
Seyal AI System Tools & Laptop Capabilities.

Collects all application, file, system, and terminal tools for laptop automation.
"""

from seyal_ai.tools.base import BaseTool
from seyal_ai.tools.browser.web_tools import (
    ClickWebElementTool,
    DownloadWebFileTool,
    FillWebFormTool,
    ManageWebTabsTool,
    NavigateWebTool,
    OpenBrowserTool,
    ReadWebPageTool,
    ScrollWebTool,
    TypeWebElementTool,
    WebSearchBrowserTool,
    get_browser_tools,
)
from seyal_ai.tools.creative import (
    Generate3DModelTool,
    GenerateBlenderScriptTool,
    GenerateImageTool,
    get_creative_tools,
)
from seyal_ai.tools.desktop.app_tools import (
    InteractAppTool,
    MultiStepTaskTool,
    ReadAppContentTool,
    ScrollAppTool,
    get_desktop_automation_tools,
)
from seyal_ai.tools.devices import (
    ExecuteCrossDeviceCommandTool,
    HandoffTaskTool,
    ListDevicesTool,
    ManageDeviceAccessTool,
    TransferFileCrossDeviceTool,
    get_device_tools,
)
from seyal_ai.tools.documents import (
    CompareDocumentsTool,
    CreateOfficeDocumentTool,
    ReadDocumentTool,
    get_document_tools,
)
from seyal_ai.tools.hud import (
    PlayVideoOverlayTool,
    ShowContentOverlayTool,
    ShowNewsOverlayTool,
    StartQuizOverlayTool,
    get_hud_overlay_tools,
)
from seyal_ai.tools.memory.memory_tools import (
    ClearMemoryTool,
    DeleteMemoryTool,
    ManageMemorySettingsTool,
    RecallMemoryTool,
    SearchMemoryTool,
    StoreMemoryTool,
    get_memory_tools,
)
from seyal_ai.tools.personal import (
    AddStandingRuleTool,
    ConfigureProactiveCheckinsTool,
    ListRemindersAndProfileTool,
    RememberUserFactTool,
    SetReminderTool,
    get_personal_hub_tools,
)
from seyal_ai.tools.system.apps import (
    CloseApplicationTool,
    ListApplicationsTool,
    OpenApplicationTool,
    SearchApplicationsTool,
    SwitchApplicationTool,
    WindowStateTool,
)
from seyal_ai.tools.system.basic import (
    GetCurrentTimeTool,
    GetSystemInfoTool,
    GetWeatherTool,
    SearchWebTool,
    SetVolumeTool,
    get_starter_tools,
)
from seyal_ai.tools.system.clap_tools import ManageClapLaunchTool
from seyal_ai.tools.system.files import (
    CompressFilesTool,
    CopyFileTool,
    CreateFileTool,
    CreateFolderTool,
    DeletePathTool,
    EditFileTool,
    ExtractArchiveTool,
    MoveFileTool,
    ReadFileTool,
    RenameFileTool,
    SearchFilesTool,
)
from seyal_ai.tools.system.os_control import (
    ClipboardTool,
    ExtendedSystemInfoTool,
    LockScreenTool,
    ScreenshotTool,
    VolumeControlTool,
)
from seyal_ai.tools.system.plugin_tools import ManagePluginsTool
from seyal_ai.tools.system.undo_tools import UndoLastActionTool
from seyal_ai.tools.terminal.command import ExecuteCommandTool
from seyal_ai.tools.vision.screen_tools import (
    ClickElementTool,
    DescribeScreenTool,
    GetActiveWindowTool,
    LocateElementTool,
    ReadScreenTextTool,
    TypeIntoElementTool,
    get_vision_tools,
)


def get_laptop_tools() -> list[BaseTool]:
    """Return all laptop system, vision, browser, and desktop automation tools."""
    return [
        # Application tools
        OpenApplicationTool(),
        CloseApplicationTool(),
        SwitchApplicationTool(),
        SearchApplicationsTool(),
        ListApplicationsTool(),
        WindowStateTool(),
        # File tools
        SearchFilesTool(),
        CreateFileTool(),
        ReadFileTool(),
        EditFileTool(),
        RenameFileTool(),
        CopyFileTool(),
        MoveFileTool(),
        CreateFolderTool(),
        DeletePathTool(),
        CompressFilesTool(),
        ExtractArchiveTool(),
        # System & OS tools
        VolumeControlTool(),
        ScreenshotTool(),
        ClipboardTool(),
        ExtendedSystemInfoTool(),
        LockScreenTool(),
        UndoLastActionTool(),
        ManageClapLaunchTool(),
        ManagePluginsTool(),
        GetCurrentTimeTool(),
        SearchWebTool(),
        # Terminal command execution
        ExecuteCommandTool(),
        # Vision & Screen tools
        *get_vision_tools(),
        # Document & Office Studio tools
        *get_document_tools(),
        # 3D & Creative Studio tools
        *get_creative_tools(),
        # Browser tools
        *get_browser_tools(),
        # Desktop automation tools
        *get_desktop_automation_tools(),
        # Memory tools
        *get_memory_tools(),
        # Personal hub tools (reminders, bio-data, standing rules)
        *get_personal_hub_tools(),
        # In-cockpit HUD overlay tools (news, video, quiz, content review)
        *get_hud_overlay_tools(),
        # Cross-device ecosystem tools
        *get_device_tools(),
    ]


__all__ = [
    # Apps
    "OpenApplicationTool",
    "CloseApplicationTool",
    "SwitchApplicationTool",
    "SearchApplicationsTool",
    "ListApplicationsTool",
    "WindowStateTool",
    # Files
    "SearchFilesTool",
    "CreateFileTool",
    "ReadFileTool",
    "EditFileTool",
    "RenameFileTool",
    "CopyFileTool",
    "MoveFileTool",
    "CreateFolderTool",
    "DeletePathTool",
    "CompressFilesTool",
    "ExtractArchiveTool",
    # OS Control
    "VolumeControlTool",
    "ScreenshotTool",
    "ClipboardTool",
    "ExtendedSystemInfoTool",
    "UndoLastActionTool",
    "ManageClapLaunchTool",
    "ManagePluginsTool",
    # Terminal
    "ExecuteCommandTool",
    # Vision & Screen
    "DescribeScreenTool",
    "LocateElementTool",
    "ClickElementTool",
    "TypeIntoElementTool",
    "ReadScreenTextTool",
    "GetActiveWindowTool",
    "get_vision_tools",
    # Documents & Office Studio
    "ReadDocumentTool",
    "CreateOfficeDocumentTool",
    "CompareDocumentsTool",
    "get_document_tools",
    # 3D & Creative Studio
    "Generate3DModelTool",
    "GenerateImageTool",
    "GenerateBlenderScriptTool",
    "get_creative_tools",
    # Browser
    "OpenBrowserTool",
    "NavigateWebTool",
    "WebSearchBrowserTool",
    "ClickWebElementTool",
    "TypeWebElementTool",
    "ScrollWebTool",
    "ReadWebPageTool",
    "ManageWebTabsTool",
    "DownloadWebFileTool",
    "FillWebFormTool",
    "get_browser_tools",
    # Desktop Automation
    "InteractAppTool",
    "ScrollAppTool",
    "ReadAppContentTool",
    "MultiStepTaskTool",
    "get_desktop_automation_tools",
    # Memory
    "StoreMemoryTool",
    "RecallMemoryTool",
    "SearchMemoryTool",
    "DeleteMemoryTool",
    "ClearMemoryTool",
    "ManageMemorySettingsTool",
    # Personal Hub
    "SetReminderTool",
    "RememberUserFactTool",
    "AddStandingRuleTool",
    "ListRemindersAndProfileTool",
    "ConfigureProactiveCheckinsTool",
    "get_personal_hub_tools",
    # HUD Overlays
    "ShowNewsOverlayTool",
    "PlayVideoOverlayTool",
    "StartQuizOverlayTool",
    "ShowContentOverlayTool",
    "get_hud_overlay_tools",
    # Devices
    "ListDevicesTool",
    "ExecuteCrossDeviceCommandTool",
    "TransferFileCrossDeviceTool",
    "HandoffTaskTool",
    "ManageDeviceAccessTool",
    "get_device_tools",
    # Basic
    "GetCurrentTimeTool",
    "GetSystemInfoTool",
    "GetWeatherTool",
    "SetVolumeTool",
    "SearchWebTool",
    "get_starter_tools",
    "get_laptop_tools",
]
