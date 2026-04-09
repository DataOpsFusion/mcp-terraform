from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from helpers import (  # noqa: E402
    build_target_args,
    build_var_args,
    enforce_destructive_confirmation,
    resolve_workspace_path,
    validate_workspace_name,
)


class TerraformHelpersTest(unittest.TestCase):
    def test_validate_workspace_name_accepts_nested_relative_paths(self) -> None:
        self.assertEqual(validate_workspace_name("terraform/dev-workstation"), "terraform/dev-workstation")

    def test_validate_workspace_name_rejects_bad_paths(self) -> None:
        for value in ("", " ", "/abs", "..", "../x", "x/../y", "bad name"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_workspace_name(value)

    def test_resolve_workspace_path_accepts_workspace_with_tf_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "stack"
            ws.mkdir()
            (ws / "main.tf").write_text('terraform {}')

            resolved = resolve_workspace_path(base, "stack")

            self.assertEqual(resolved, ws.resolve())

    def test_resolve_workspace_path_rejects_missing_tf_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            ws = base / "stack"
            ws.mkdir()

            with self.assertRaises(ValueError):
                resolve_workspace_path(base, "stack")

    def test_build_var_args_validates_keys(self) -> None:
        self.assertEqual(
            build_var_args({"vm_name": "test", "count": 2}),
            ["-var", "vm_name=test", "-var", "count=2"],
        )
        with self.assertRaises(ValueError):
            build_var_args({"bad-key": "x"})

    def test_build_target_args_validates_values(self) -> None:
        self.assertEqual(
            build_target_args(["module.network", "proxmox_vm_qemu.vm"]),
            ["-target", "module.network", "-target", "proxmox_vm_qemu.vm"],
        )
        with self.assertRaises(ValueError):
            build_target_args(["bad target"])

    def test_enforce_destructive_confirmation_requires_explicit_match(self) -> None:
        with self.assertRaises(ValueError):
            enforce_destructive_confirmation(
                action="Destroy",
                workspace="prod",
                confirmed=False,
                confirm_workspace_name="prod",
            )

        with self.assertRaises(ValueError):
            enforce_destructive_confirmation(
                action="Destroy",
                workspace="prod",
                confirmed=True,
                confirm_workspace_name="stage",
            )


if __name__ == "__main__":
    unittest.main()
