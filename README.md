# mcp-terraform

Terraform control plane for the homelab. Provision, inspect, and destroy infrastructure workspaces — with mandatory dry-run before any apply.

## Tools

| Tool | Description |
|------|-------------|
| `terraform_list_workspaces` | List available Terraform workspaces |
| `terraform_provision` | Plan or apply a workspace (`dry_run=True` required first) |
| `terraform_state_list` | List resources in a workspace's state |
| `terraform_output` | Read output values from a workspace |
| `terraform_destroy` | Destroy a workspace (requires `confirmed=True` + exact `confirm_workspace_name`) |

## Usage

```
1. terraform_list_workspaces()
2. terraform_provision(workspace="vm-1001", dry_run=True)   ← always first
3. terraform_provision(workspace="vm-1001", dry_run=False, confirmed=True, confirm_workspace_name="vm-1001")
4. terraform_state_list(workspace="vm-1001")                ← verify
```

> `terraform_destroy()` requires both `confirmed=True` **and** `confirm_workspace_name` matching exactly. Partial destroys must use `targets=[]`.

## Environment Variables

| Variable | Description |
|----------|-------------|
| `TERRAFORM_DIR` | Path to Terraform workspaces root |
| `PORT` | SSE port to bind |

## MCP Connection

```json
{
  "type": "sse",
  "url": "http://<host>:<PORT>/sse"
}
```

## CI/CD

Images are built on every push to `main` and pushed to:
- Harbor: `harbor.homeserverlocal.com/mcp/mcp-terraform:latest`
- Docker Hub: `dataopsfusion/mcp-terraform:latest`

