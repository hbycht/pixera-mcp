"""Sort API methods into read, write and critical.

Each level has its own MCP tool, so the MCP client can ask before every
critical call while reads run without a prompt. Critical means: deletes data,
touches files or the project on disk, runs code, or stops, restarts or shuts
down systems.
"""

from __future__ import annotations

from typing import Literal

Level = Literal["read", "write", "critical"]

CRITICAL_PREFIXES = (
    "remove",
    "delete",
    "clear",
    "close",
    "shutdown",
    "shutDown",
    "restart",
    "kill",
    "import",
    "multiUser",
    "loadProject",
    "saveProject",
    "runJsScript",
    "readFileString",
    "writeFileString",
    "dynamicRebuild",
    "takeOverAllClients",
    "lockUi",
    "unlockUi",
    "toggleLockUi",
    "startLiveSystem",
    "stopLiveSystem",
    "startEngine",
    "resetEngine",
    "replaceResourcesByString",
    "moveMappingsToOutputs",
    "triggerBackup",
    "launchVirtualWorld",
    "runUnreal",
    "distributeProjectToClients",
    "transcodeWith",
    "setAllAssignedOutputs",
)

READ_PREFIXES = ("get", "is", "has")
READ_NAMES = frozenset({"noop", "pollMonitoring", "ref"})


def classify(method_name: str) -> Level:
    short = method_name.rsplit(".", 1)[-1]
    if short.startswith(CRITICAL_PREFIXES):
        return "critical"
    if short in READ_NAMES or short.startswith(READ_PREFIXES):
        return "read"
    return "write"
