from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    base: Path
    terraform_bin: str
    port: int


def load_settings(environ: dict[str, str] | None = None) -> Settings:
    env = environ if environ is not None else os.environ
    return Settings(
        base=Path(env.get("TERRAFORM_BASE", "/devops")).resolve(),
        terraform_bin=(env.get("TERRAFORM_BIN", "terraform").strip() or "terraform"),
        port=int(env.get("PORT", "8098")),
    )
