"""Shared validation and argument builders for Terraform MCP."""

from __future__ import annotations

import re
from pathlib import Path

_VALID_VAR_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_VALID_WORKSPACE = re.compile(r"^[A-Za-z0-9_.\-/]+$")


def validate_workspace_name(workspace: str) -> str:
    """Validate workspace name/path segment and return normalized value."""
    ws = (workspace or "").strip()
    if not ws:
        raise ValueError("workspace is required.")
    if ws in (".", "..") or ws.startswith("/"):
        raise ValueError("workspace must be a relative directory under TERRAFORM_BASE.")
    if ".." in ws.split("/"):
        raise ValueError("workspace must not include parent path segments.")
    if not _VALID_WORKSPACE.fullmatch(ws):
        raise ValueError("workspace contains unsupported characters.")
    return ws


def resolve_workspace_path(terraform_base: Path, workspace: str, require_tf_files: bool = True) -> Path:
    """Resolve and validate workspace path under terraform_base."""
    if not terraform_base.exists():
        raise ValueError(f"TERRAFORM_BASE does not exist: {terraform_base}")
    if not terraform_base.is_dir():
        raise ValueError(f"TERRAFORM_BASE is not a directory: {terraform_base}")

    ws = validate_workspace_name(workspace)
    resolved = (terraform_base / ws).resolve()
    try:
        resolved.relative_to(terraform_base)
    except ValueError as exc:
        raise ValueError(f"Workspace path {workspace!r} escapes base directory.") from exc

    if not resolved.is_dir():
        raise ValueError(f"Workspace '{workspace}' not found under {terraform_base}.")
    if require_tf_files and not any(resolved.glob("*.tf")):
        raise ValueError(f"Workspace '{workspace}' has no Terraform (*.tf) files.")
    return resolved


def build_var_args(var_overrides: dict | None) -> list[str]:
    """Build validated '-var key=value' Terraform arguments."""
    if not var_overrides:
        return []
    if not isinstance(var_overrides, dict):
        raise ValueError("var_overrides must be a dictionary.")

    args: list[str] = []
    for key, value in var_overrides.items():
        k = str(key).strip()
        if not _VALID_VAR_KEY.fullmatch(k):
            raise ValueError(f"Invalid Terraform variable name: {key!r}")
        args += ["-var", f"{k}={value}"]
    return args


def build_target_args(targets: list | None) -> list[str]:
    """Build validated '-target addr' Terraform arguments."""
    if not targets:
        return []
    if not isinstance(targets, list):
        raise ValueError("targets must be a list of resource addresses.")

    args: list[str] = []
    for raw in targets:
        target = str(raw).strip()
        if not target:
            raise ValueError("targets must not include empty values.")
        if any(ch.isspace() for ch in target):
            raise ValueError(f"Invalid target {raw!r}: whitespace is not allowed.")
        args += ["-target", target]
    return args


def enforce_destructive_confirmation(
    *,
    action: str,
    workspace: str,
    confirmed: bool,
    confirm_workspace_name: str | None,
) -> None:
    """Raise ValueError if a destructive action is not explicitly confirmed."""
    verb = action.strip().lower() or "operation"
    if not confirmed:
        raise ValueError(f"{action} blocked. Set confirmed=True to {verb}.")
    if confirm_workspace_name != workspace:
        raise ValueError(f"{action} blocked. confirm_workspace_name must exactly match workspace.")
