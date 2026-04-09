from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from helpers import build_target_args, build_var_args, enforce_destructive_confirmation, resolve_workspace_path
from settings import Settings

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape codes from text (fallback in case TF_CLI_ARGS_* is ignored)."""
    return _ANSI_RE.sub("", text)


@contextlib.contextmanager
def _workspace_lock(workspace_dir: Path):
    """File-based lock to prevent concurrent apply/destroy on the same workspace."""
    lock_file = workspace_dir / ".tflock"
    with open(lock_file, "w") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


@dataclass
class TerraformService:
    settings: Settings

    def _run(self, cmd: list[str], cwd, timeout: int = 600) -> dict:
        """Run a subprocess command with specific Terraform environment variables."""
        env = os.environ.copy()
        env["TF_IN_AUTOMATION"] = "1"
        env["TF_CLI_ARGS_plan"] = "-no-color"
        env["TF_CLI_ARGS_apply"] = "-no-color"
        env["TF_CLI_ARGS_destroy"] = "-no-color"
        env["TF_CLI_ARGS_init"] = "-no-color"
        env["TF_CLI_ARGS_output"] = "-no-color"
        try:
            result = subprocess.run(
                cmd,
                cwd=str(cwd),
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
                check=False,
            )
            return {
                "returncode": result.returncode,
                "stdout": _strip_ansi(result.stdout.strip()),
                "stderr": _strip_ansi(result.stderr.strip()),
                "success": result.returncode == 0,
            }
        except subprocess.TimeoutExpired:
            raise RuntimeError(f"Command timed out after {timeout}s")
        except Exception as exc:
            raise RuntimeError(f"Command execution failed: {exc}")

    def list_workspaces(self) -> dict:
        """List all available Terraform workspaces based on the base directory."""
        if not self.settings.base.exists():
            raise FileNotFoundError(f"TERRAFORM_BASE does not exist: {self.settings.base}")
        
        workspaces = []
        for item in sorted(self.settings.base.iterdir()):
            if item.is_dir() and any(item.glob("*.tf")):
                tf_files = [f.name for f in sorted(item.glob("*.tf"))]
                has_state = (item / "terraform.tfstate").exists()
                workspaces.append({
                    "workspace": item.name,
                    "path": str(item.relative_to(self.settings.base)),
                    "tf_files": tf_files,
                    "has_state": has_state,
                })
            elif item.is_dir():
                for sub in sorted(item.iterdir()):
                    if sub.is_dir() and any(sub.glob("*.tf")):
                        tf_files = [f.name for f in sorted(sub.glob("*.tf"))]
                        has_state = (sub / "terraform.tfstate").exists()
                        workspaces.append({
                            "workspace": f"{item.name}/{sub.name}",
                            "path": str(sub.relative_to(self.settings.base)),
                            "tf_files": tf_files,
                            "has_state": has_state,
                        })
        return {"workspaces": workspaces, "count": len(workspaces)}

    def provision(
        self,
        workspace: str,
        dry_run: bool = True,
        confirmed: bool = False,
        confirm_workspace_name: Optional[str] = None,
        targets: Optional[list] = None,
        var_overrides: Optional[dict] = None,
        init: bool = True,
    ) -> dict:
        """Provision a workspace by running init, plan, and apply."""
        wd = resolve_workspace_path(self.settings.base, workspace)
        var_args = build_var_args(var_overrides)
        target_args = build_target_args(targets)

        if not dry_run:
            enforce_destructive_confirmation(
                action="Apply",
                workspace=workspace,
                confirmed=confirmed,
                confirm_workspace_name=confirm_workspace_name,
            )

        results = {}
        if init:
            r = self._run([self.settings.terraform_bin, "init", "-upgrade=false"], wd, timeout=120)
            results["init"] = {"success": r["success"], "output": r["stdout"], "stderr": r["stderr"] or None}
            if not r["success"]:
                raise RuntimeError(f"Terraform init failed: {r['stderr'] or r['stdout']}")

        plan_file = None
        plan_cmd = [self.settings.terraform_bin, "plan"] + var_args + target_args
        if not dry_run:
            tmp = tempfile.NamedTemporaryFile(prefix="tfplan_", suffix=".bin", dir=str(wd), delete=False)
            tmp.close()
            plan_file = tmp.name
            plan_cmd += ["-out", plan_file]
            
        r = self._run(plan_cmd, wd, timeout=300)
        results["plan"] = {"success": r["success"], "output": r["stdout"], "stderr": r["stderr"] or None}
        if not r["success"]:
            if plan_file:
                try:
                    os.unlink(plan_file)
                except OSError:
                    pass
            raise RuntimeError(f"Terraform plan failed: {r['stderr'] or r['stdout']}")
            
        if dry_run:
            return {"stage": "plan", "dry_run": True, "success": True, **results}

        apply_cmd = (
            [self.settings.terraform_bin, "apply", "-auto-approve", plan_file]
            if plan_file else [self.settings.terraform_bin, "apply", "-auto-approve"] + var_args + target_args
        )
        with _workspace_lock(wd):
            r = self._run(apply_cmd, wd, timeout=600)
        results["apply"] = {"success": r["success"], "output": r["stdout"], "stderr": r["stderr"] or None}
        
        if plan_file:
            try:
                os.unlink(plan_file)
            except OSError:
                pass
                
        if not r["success"]:
            raise RuntimeError(f"Terraform apply failed: {r['stderr'] or r['stdout']}")
            
        return {"stage": "apply", "dry_run": False, "success": r["success"], **results}

    def state_list(self, workspace: str) -> dict:
        """List resources in the workspace's state."""
        wd = resolve_workspace_path(self.settings.base, workspace)
        r = self._run([self.settings.terraform_bin, "state", "list"], wd, timeout=60)
        if not r["success"]:
            raise RuntimeError(f"Terraform state list failed: {r['stderr'] or r['stdout']}")
        resources = [line for line in r["stdout"].splitlines() if line.strip()]
        return {"workspace": workspace, "resources": resources, "count": len(resources)}

    def state_show(self, workspace: str, resource: str) -> dict:
        """Show the attributes of a single resource in the state."""
        resource_value = (resource or "").strip()
        if not resource_value:
            raise ValueError("resource is required.")
        wd = resolve_workspace_path(self.settings.base, workspace)
        r = self._run([self.settings.terraform_bin, "state", "show", resource_value], wd, timeout=60)
        if not r["success"]:
            raise RuntimeError(f"Terraform state show failed: {r['stderr'] or r['stdout']}")
        return {
            "workspace": workspace,
            "resource": resource_value,
            "success": r["success"],
            "output": r["stdout"],
            "stderr": r["stderr"] or None,
        }

    def output(self, workspace: str, name: Optional[str] = None) -> dict:
        """Read outputs from a workspace."""
        wd = resolve_workspace_path(self.settings.base, workspace)
        cmd = [self.settings.terraform_bin, "output", "-json"]
        if name:
            output_name = name.strip()
            if not output_name:
                raise ValueError("name must not be empty.")
            cmd.append(output_name)
        r = self._run(cmd, wd, timeout=60)
        if not r["success"]:
            raise RuntimeError(f"Terraform output failed: {r['stderr'] or r['stdout']}")
        try:
            return {"workspace": workspace, "outputs": json.loads(r["stdout"]), "error": None}
        except json.JSONDecodeError:
            return {
                "workspace": workspace,
                "outputs": None,
                "raw": r["stdout"],
                "error": "JSON parsing failed — raw output returned",
                "error_type": "json_parse_error",
            }

    def destroy(
        self,
        workspace: str,
        confirm_workspace_name: str,
        confirmed: bool = False,
        targets: Optional[list] = None,
        var_overrides: Optional[dict] = None,
    ) -> dict:
        """Destroy resources in a workspace."""
        if confirm_workspace_name != workspace:
            raise ValueError(
                f"Confirmation mismatch. You passed confirm_workspace_name='{confirm_workspace_name}' "
                f"but workspace='{workspace}'. They must match exactly to proceed."
            )
        if not targets:
            raise ValueError(
                "Destroying an entire workspace is blocked without targets. "
                "Specify the exact resources to destroy via targets=[...] to proceed."
            )
            
        enforce_destructive_confirmation(
            action="Destroy",
            workspace=workspace,
            confirmed=confirmed,
            confirm_workspace_name=confirm_workspace_name,
        )
        wd = resolve_workspace_path(self.settings.base, workspace)
        var_args = build_var_args(var_overrides)
        target_args = build_target_args(targets)
        
        cmd = [self.settings.terraform_bin, "destroy", "-auto-approve"] + var_args + target_args
        with _workspace_lock(wd):
            r = self._run(cmd, wd, timeout=600)
        
        if not r["success"]:
            raise RuntimeError(f"Terraform destroy failed: {r['stderr'] or r['stdout']}")
            
        return {
            "workspace": workspace,
            "targets": targets,
            "success": r["success"],
            "output": r["stdout"],
            "stderr": r["stderr"] or None,
        }
