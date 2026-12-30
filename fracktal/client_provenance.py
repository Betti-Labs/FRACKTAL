"""Client identity and interaction provenance helpers.

Claimed agent identity (``agent_id`` strings in records or CLI arguments) is not
proof that a native client connected. Only an MCP server request can record a
``client_interactions`` row, and only a successful call whose MCP initialize
``clientInfo`` matches a supported client family is counted as verified client
evidence. MCP ``clientInfo`` is self-declared by the client, not
cryptographically authenticated; the stored basis says so.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

# Match the declared MCP clientInfo name/version to a supported client family.
# These are self-declared handshake values, never a password or credential.
CLIENT_NAME_PATTERNS = (
    ("codex", ("codex",)),
    ("claude_code", ("claude-code", "claude_code", "claude")),
    ("freebuff", ("freebuff", "codebuff")),
    ("cursor", ("cursor",)),
)

GENERIC_PROBE_NAMES = {
    "",
    "mcp",
    "mcp-client",
    "mcp-client-python",
    "mcp-python-sdk",
    "fracktal-probe",
    "fracktal_probe",
    "fracktal-test-connection",
}


def classify_client_info(name: Optional[str], version: Optional[str] = None) -> Dict[str, Any]:
    """Classify an MCP initialize clientInfo name.

    Returns a dict with client, identity_status, is_generic_probe and evidence.
    Unknown or generic names are never guessed into a supported client.
    """
    raw = str(name).strip() if name is not None else ""
    lowered = raw.lower()
    evidence = {
        "source": "mcp_initialize_client_info",
        "name": raw or None,
        "version": str(version) if version is not None else None,
        "authenticated": False,
        "note": "Client-supplied in the MCP initialize handshake. It is evidence, not authentication.",
    }
    is_probe = (
        lowered in GENERIC_PROBE_NAMES
        or "probe" in lowered
        or "test-connection" in lowered
        or lowered.startswith("fracktal-probe")
    )
    if is_probe:
        return {
            "client": None,
            "identity_status": "generic_probe",
            "is_generic_probe": True,
            "basis": "generic probe or unnamed MCP SDK client; not a native client call",
            "evidence": evidence,
        }
    for client, needles in CLIENT_NAME_PATTERNS:
        if any(needle in lowered for needle in needles):
            return {
                "client": client,
                "identity_status": "declared_client_info_match",
                "is_generic_probe": False,
                "basis": f"MCP initialize clientInfo name matches {client} (self-declared, not authenticated)",
                "evidence": evidence,
            }
    return {
        "client": None,
        "identity_status": "unknown",
        "is_generic_probe": False,
        "basis": "MCP clientInfo did not match a supported client family; identity unverified",
        "evidence": evidence,
    }


def interaction_is_verified(row: Dict[str, Any], client: Optional[str] = None) -> bool:
    """True only for a successful, non-probe, matched-client MCP interaction."""
    if not row:
        return False
    if row.get("identity_status") != "declared_client_info_match":
        return False
    if row.get("outcome") != "succeeded":
        return False
    if int(row.get("is_generic_probe") or 0):
        return False
    if client is not None and row.get("client") != client:
        return False
    return bool(row.get("client"))
