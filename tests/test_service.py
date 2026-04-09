from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.terraform_service import TerraformService
from settings import Settings


class TerraformServiceTest(unittest.TestCase):
    def test_list_workspaces_uses_settings_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            stack = base / "stack"
            stack.mkdir()
            (stack / "main.tf").write_text("terraform {}\n")
            service = TerraformService(Settings(base=base, terraform_bin="terraform", port=8098))

            result = service.list_workspaces()

            self.assertEqual(result["count"], 1)
            self.assertEqual(result["workspaces"][0]["workspace"], "stack")


if __name__ == "__main__":
    unittest.main()
