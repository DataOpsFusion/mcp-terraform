#!/usr/bin/env python3
"""Terraform MCP Server — provision and inspect homelab infrastructure."""

from __future__ import annotations

from typing import Optional, List, Dict, Any

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from services.terraform_service import TerraformService
from settings import load_settings

_SERVICE = TerraformService(load_settings())

mcp = FastMCP(
    "terraform-mcp",
    instructions=(
        "Terraform control plane for the homelab. "
        "Workflow: "
        "1. Call terraform_list_workspaces() to discover workspaces (e.g. 'vm-1001', 'networking/vlan10'). "
        "2. Call terraform_provision(workspace='...', dry_run=True) to preview — always do this first. "
        "3. If the plan looks correct, apply with terraform_provision(workspace='...', dry_run=False, confirmed=True, confirm_workspace_name='...'). "
        "4. After apply, call terraform_state_list() or terraform_output() to verify. "
        "terraform_destroy() requires confirmed=True AND confirm_workspace_name matching exactly — partial destroys must use targets=[]. "
        "Never skip the dry_run step unless the user explicitly asks to apply immediately."
    ),
)


class WorkspaceInfo(BaseModel):
    """Information about a Terraform workspace."""
    workspace: str = Field(..., description="The name of the workspace.")
    path: str = Field(..., description="The path to the workspace relative to the base directory.")
    tf_files: List[str] = Field(..., description="List of Terraform files in the workspace.")
    has_state: bool = Field(..., description="Whether the workspace has a state file.")

class ListWorkspacesResponse(BaseModel):
    """Response containing a list of workspaces."""
    workspaces: List[WorkspaceInfo] = Field(..., description="List of workspaces.")
    count: int = Field(..., description="Total number of workspaces.")

class CommandResult(BaseModel):
    """Result of a Terraform command execution."""
    success: bool = Field(..., description="Whether the command was successful.")
    output: str = Field(..., description="Standard output from the command.")
    stderr: Optional[str] = Field(None, description="Standard error from the command.")

class ProvisionResponse(BaseModel):
    """Response after provisioning a workspace."""
    stage: str = Field(..., description="The last stage executed (e.g., plan, apply).")
    dry_run: bool = Field(..., description="Whether this was a dry run (plan only).")
    success: bool = Field(..., description="Whether the overall provision was successful.")
    init: Optional[CommandResult] = Field(None, description="Result of the init stage.")
    plan: Optional[CommandResult] = Field(None, description="Result of the plan stage.")
    apply: Optional[CommandResult] = Field(None, description="Result of the apply stage.")
    next_steps: Optional[str] = Field(None, description="Suggested next action based on the result.")

class StateListResponse(BaseModel):
    """Response containing a list of resources in a workspace's state."""
    workspace: str = Field(..., description="The workspace name.")
    resources: List[str] = Field(..., description="List of resource addresses.")
    count: int = Field(..., description="Total number of resources.")

class StateShowResponse(BaseModel):
    """Response containing the attributes of a single resource in a workspace's state."""
    workspace: str = Field(..., description="The workspace name.")
    resource: str = Field(..., description="The resource address.")
    success: bool = Field(..., description="Whether the command was successful.")
    output: str = Field(..., description="Standard output containing the resource state.")
    stderr: Optional[str] = Field(None, description="Standard error from the command.")

class OutputResponse(BaseModel):
    """Response containing workspace outputs."""
    workspace: str = Field(..., description="The workspace name.")
    outputs: Optional[Dict[str, Any]] = Field(None, description="The parsed JSON outputs.")
    raw: Optional[str] = Field(None, description="The raw output if JSON parsing failed.")

class DestroyResponse(BaseModel):
    """Response after destroying resources in a workspace."""
    workspace: str = Field(..., description="The workspace name.")
    targets: List[str] = Field(..., description="The list of targeted resources.")
    success: bool = Field(..., description="Whether the command was successful.")
    output: str = Field(..., description="Standard output from the command.")
    stderr: Optional[str] = Field(None, description="Standard error from the command.")


@mcp.tool(
    description="List all available Terraform workspaces with their state status. Call this first to discover valid workspace names before provisioning.",
    annotations={"readOnlyHint": True, "idempotentHint": True},
)
def terraform_list_workspaces() -> ListWorkspacesResponse:
    return ListWorkspacesResponse(**_SERVICE.list_workspaces())


@mcp.tool(
    description=(
        "Preview (dry_run=True, default) or apply (dry_run=False) changes to a Terraform workspace. "
        "ALWAYS run with dry_run=True first to review the plan. "
        "To apply: set dry_run=False, confirmed=True, and confirm_workspace_name matching workspace exactly."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
)
def terraform_provision(
    workspace: str = Field(..., description="Workspace name from terraform_list_workspaces(), e.g. 'vm-1001' or 'networking/vlan10'."),
    dry_run: bool = Field(True, description="If True (default), run plan only — no changes made. Set False only when user confirms."),
    confirmed: bool = Field(False, description="Must be True to apply changes (when dry_run=False)."),
    confirm_workspace_name: Optional[str] = Field(None, description="Must exactly match 'workspace' to apply. Safety check against typos."),
    targets: Optional[list[str]] = Field(None, description="Specific resources to target, e.g. ['proxmox_vm_qemu.vm1001']. Omit to target all."),
    var_overrides: Optional[dict[str, Any]] = Field(None, description="Terraform variables to override, e.g. {'vm_memory': '4096'}."),
    init: bool = Field(True, description="Run terraform init before planning. Disable only if already initialised."),
) -> ProvisionResponse:
    result = _SERVICE.provision(
        workspace=workspace,
        dry_run=dry_run,
        confirmed=confirmed,
        confirm_workspace_name=confirm_workspace_name,
        targets=targets,
        var_overrides=var_overrides,
        init=init,
    )
    next_steps = None
    if result.get("dry_run") and result.get("success"):
        next_steps = (
            f"Plan succeeded. Review the output above, then apply with: "
            f"terraform_provision(workspace='{workspace}', dry_run=False, confirmed=True, confirm_workspace_name='{workspace}')"
        )
    elif not result.get("dry_run") and result.get("success"):
        next_steps = (
            f"Apply succeeded on '{workspace}'. "
            f"Verify with terraform_state_list(workspace='{workspace}') "
            f"or terraform_output(workspace='{workspace}')."
        )
    return ProvisionResponse(**result, next_steps=next_steps)


@mcp.tool(
    description="List all managed resources in a workspace's Terraform state. Use after apply to verify what was created.",
    annotations={"readOnlyHint": True, "idempotentHint": True},
)
def terraform_state_list(
    workspace: str = Field(..., description="Workspace name, e.g. 'vm-1001' or 'networking/vlan10'."),
) -> StateListResponse:
    return StateListResponse(**_SERVICE.state_list(workspace))


@mcp.tool(
    description="Show the full attributes of a single resource in state. Use terraform_state_list() first to find valid resource addresses.",
    annotations={"readOnlyHint": True, "idempotentHint": True},
)
def terraform_state_show(
    workspace: str = Field(..., description="Workspace name, e.g. 'vm-1001'."),
    resource: str = Field(..., description="Resource address from terraform_state_list(), e.g. 'proxmox_vm_qemu.vm1001'."),
) -> StateShowResponse:
    return StateShowResponse(**_SERVICE.state_show(workspace, resource))


@mcp.tool(
    description="Read output values exported by a workspace. Useful for getting IPs, IDs, or other values produced by apply.",
    annotations={"readOnlyHint": True, "idempotentHint": True},
)
def terraform_output(
    workspace: str = Field(..., description="Workspace name, e.g. 'vm-1001'."),
    name: Optional[str] = Field(None, description="Specific output name to read. Omit to return all outputs."),
) -> OutputResponse:
    return OutputResponse(**_SERVICE.output(workspace, name))


@mcp.tool(
    description=(
        "DESTRUCTIVE: Destroy specific Terraform-managed resources. "
        "Requires confirmed=True AND confirm_workspace_name matching workspace. "
        "Full workspace destroy is blocked — you must specify targets=[]. "
        "Always run terraform_provision(dry_run=True) first to see what will be destroyed."
    ),
    annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False},
)
def terraform_destroy(
    workspace: str = Field(..., description="Workspace name, e.g. 'vm-1001'."),
    confirm_workspace_name: str = Field(..., description="Must exactly match 'workspace'. Prevents accidental target mistakes."),
    confirmed: bool = Field(False, description="Must be True to proceed. Safety gate."),
    targets: Optional[list[str]] = Field(None, description="Required: specific resources to destroy, e.g. ['proxmox_vm_qemu.vm1001']."),
    var_overrides: Optional[dict[str, Any]] = Field(None, description="Terraform variables to override during destroy."),
) -> DestroyResponse:
    return DestroyResponse(**_SERVICE.destroy(
        workspace=workspace,
        confirm_workspace_name=confirm_workspace_name,
        confirmed=confirmed,
        targets=targets,
        var_overrides=var_overrides,
    ))


@mcp.resource("terraform://workspaces")
def terraform_workspaces_resource() -> str:
    """Browse available Terraform workspaces as a resource."""
    result = _SERVICE.list_workspaces()
    workspaces = result.get("workspaces", [])
    lines = [f"Terraform workspaces ({result.get('count', 0)}):", ""]
    for ws in workspaces:
        state = "✅ has state" if ws.get("has_state") else "⬜ no state"
        lines.append(f"  {ws['workspace']} — {state}")
    return "\n".join(lines)


if __name__ == "__main__":
    mcp.run(transport="sse", host="0.0.0.0", port=_SERVICE.settings.port)
