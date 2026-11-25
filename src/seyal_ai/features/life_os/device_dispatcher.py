from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from seyal_ai.features.life_os.models import DailyBriefing, VaultRecord
from seyal_ai.features.life_os.calendar import detect_conflicts
from seyal_ai.features.life_os.email_triage import classify_email
from seyal_ai.utils.logging import get_logger

log = get_logger("life_os.device_dispatcher")


class DeviceDispatcher:
    """Smart router deciding whether an action belongs on laptop or smartphone."""
    
    def __init__(self, paired_phone_connected: bool = False):
        self.paired_phone_connected = paired_phone_connected
    
    def route_action(self, action: str, context: Dict[str, Any]) -> str:
        """Route an action to the appropriate device.
        
        Returns:
            'phone': Action should be dispatched to paired smartphone
            'laptop': Action should be executed on local laptop
            'none': Action cannot be determined / no suitable device
        """
        action_lower = action.lower()
        
        # Telephonic / communication tasks go to phone
        if any(keyword in action_lower for keyword in ["call", "sms", "text", "whatsapp", "message"]):
            if self.paired_phone_connected:
                log.info("Routing %s to paired smartphone", action)
                return "phone"
            else:
                log.warning("Phone not connected for %s", action)
                return "none"
        
        # Code execution / terminal tasks go to laptop
        if any(keyword in action_lower for keyword in ["run test", "execute", "terminal", "command", "deploy"]):
            log.info("Routing %s to local laptop", action)
            return "laptop"
        
        # Calendar / scheduling tasks can go to either
        if any(keyword in action_lower for keyword in ["schedule", "calendar", "event", "meeting"]):
            if self.paired_phone_connected:
                log.info("Routing %s to smartphone (synced)", action)
                return "phone"
            log.info("Routing %s to local laptop", action)
            return "laptop"
        
        # Default: ambiguous - check context
        log.warning("Ambiguous action %s, checking context", action)
        
        # Check if there's phone-dependent context
        if "phone" in context or "contact" in context:
            log.info("Context suggests phone for %s", action)
            return "phone"
        
        # Default to laptop for unknown actions
        log.info("Default routing %s to laptop", action)
        return "laptop"
    
    def dispatch_sms(self, phone_number: str, message: str) -> bool:
        """Dispatch an SMS via the paired smartphone."""
        if not self.paired_phone_connected:
            log.error("Cannot dispatch SMS: phone not connected")
            return False
        log.info("Dispatching SMS to %s: %s", phone_number, message[:30] + "...")
        # In a real implementation, this would send via ADB/WebSocket
        return True
    
    def dispatch_call(self, phone_number: str) -> bool:
        """Dispatch a call via the paired smartphone."""
        if not self.paired_phone_connected:
            log.error("Cannot dispatch call: phone not connected")
            return False
        log.info("Dispatching call to %s", phone_number)
        # In a real implementation, this would send via ADB/WebSocket
        return True
    
    def execute_terminal_command(self, command: str) -> str:
        """Execute a terminal command on the local laptop."""
        log.info("Executing terminal command: %s", command[:50] + "...")
        # In a real implementation, this would run via subprocess
        return f"Command output for: {command}"