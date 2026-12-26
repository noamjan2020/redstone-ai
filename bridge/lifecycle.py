"""Attach only to an explicitly launched, isolated Fabric profile."""
import time
from .link import DATA, call

TOOLS = [
    dict(name="lab_open",description="Connect to the running Redstone AI lab. The player launches the Fabric profile and chooses the mode.",
         inputSchema={"type":"object","additionalProperties":False,"properties":{
             "mode":{"type":"string","enum":["headless","visual"]}}}),
    dict(name="lab_close",description="After player approval, save and shut down only the Redstone AI lab. Transient undo history and traces are lost.",
         inputSchema={"type":"object","additionalProperties":False,"properties":{}})
]


def close():
    status = call("close_lab", {})
    until = time.monotonic() + 25
    while time.monotonic() < until:
        if not (DATA / "endpoint.json").exists():
            return dict(closed=True, tick=status["tick"], mode=status["mode"])
        time.sleep(0.2)
    raise RuntimeError("Saving has not finished. Check the game before relaunching.")


def open_lab(mode=None):
    status = call("status", {})
    if mode and status["mode"] != mode:
        raise RuntimeError("Ask the player to save and relaunch the dedicated profile in the requested mode.")
    return status
