"""Per-user preferences shared by source and portable builds."""

from dataclasses import asdict, dataclass, fields
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .source import profile


def settings_file() -> Path:
    local = Path(os.environ.get("LOCALAPPDATA") or profile() / "AppData" / "Local")
    return local / "PetConverterFromCodexToAntigravity" / "settings.json"


@dataclass(frozen=True)
class Preferences:
    language: str = ""
    codex_pets: str = ""
    antigravity_exe: str = ""
    antigravity_pets: str = ""

    @classmethod
    def load(cls, path: Path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        if not isinstance(data, dict):
            return cls()
        return cls(**{field.name: data[field.name] for field in fields(cls)
                      if isinstance(data.get(field.name), str)})

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as temporary:
            staging = Path(temporary.name)
        try:
            staging.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staging.replace(path)
        finally:
            staging.unlink(missing_ok=True)

    def codex_root(self):
        return Path(self.codex_pets) if self.codex_pets else None

    def custom_root(self):
        return Path(self.antigravity_pets) if self.antigravity_pets else None
