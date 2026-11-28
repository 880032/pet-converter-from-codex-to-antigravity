"""Install packs outside the plugin tree and retain recoverable backups."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
import msvcrt
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from PIL import Image

from .i18n import tr

from .conversion import COLOR_FIELDS, SHEET, Pack, json_bytes, prepare, target_id
from .source import META_LIMIT, Pet, PetError, codex_roots, json_object, profile, read_small, safe_parts

MARKER = ".pet-converter.json"


def reparse(path: Path) -> bool:
    return bool(getattr(path.lstat(), "st_file_attributes", 0) & 0x400) or path.is_symlink()


@dataclass(frozen=True)
class Entry:
    path: Path
    id: str
    source_id: str
    built_in: bool
    unsafe: bool = False

    def matches(self, identifier: str) -> bool:
        return identifier in {self.id.casefold(), self.path.name.casefold()}


class Conflict(PetError):
    def __init__(self, entries: list[Entry], signature: tuple):
        super().__init__(tr('同じ ID を使用する Pet が存在します。'))
        self.entries = entries
        self.signature = signature
        self.can_overwrite = len(entries) == 1 and not (entries[0].built_in or entries[0].unsafe)


@dataclass(frozen=True)
class Result:
    action: str
    identifier: str
    path: Path
    backup: Path | None = None


def raise_walk_error(error):
    raise error


def same_content(entry: Entry, pack: Pack) -> bool:
    if entry.unsafe:
        return False
    path = entry.path
    try:
        expected = set(pack.assets) | {"pet.json", SHEET}
        found = set()
        for current, dirs, files in os.walk(path, onerror=raise_walk_error):
            current = Path(current)
            if any(reparse(current / name) for name in dirs + files):
                return False
            found.update((current / name).relative_to(path).as_posix() for name in files)
        if found - {MARKER} != expected:
            return False
        if json_object(read_small(path / "pet.json", META_LIMIT)) != pack.metadata:
            return False
        with Image.open(BytesIO(read_small(path / SHEET))) as image:
            if image.mode != "RGBA" or image.size != pack.atlas.size or image.n_frames > 1:
                return False
            fields = [field for field in COLOR_FIELDS if field != "srgb" or not pack.atlas.info.get("icc_profile")]
            if any(image.info.get(field) != pack.atlas.info.get(field) for field in fields):
                return False
            if image.tobytes() != pack.atlas.tobytes():
                return False
        return all(read_small(path.joinpath(*safe_parts(name))) == data for name, data in pack.assets.items())
    except (OSError, ValueError, TypeError):
        return False


def signature(entries: list[Entry]) -> tuple:
    def stamps(path: Path):
        paths = [path]
        if path.is_dir() and not reparse(path):
            paths.extend(sorted(path.iterdir()))
        return tuple((item.name, item.lstat().st_mtime_ns, item.lstat().st_size) for item in paths)

    return tuple((entry, stamps(entry.path)) for entry in entries)


class InstallStore:
    def __init__(self, root: Path | None = None, built_ins: Path | None = None):
        self.root = root if root is not None else profile() / ".antigravity-pet" / "pets"
        self.built_ins = built_ins if built_ins is not None else (
            profile() / ".gemini" / "config" / "plugins" / "antigravity-pet" / "pets"
        )
        self.backups = self.root.parent / "converter-backups"

    def entries(self) -> list[Entry]:
        result = []
        for base, built_in in ((self.root, False), (self.built_ins, True)):
            if not base.exists():
                continue
            if not base.is_dir() or (not built_in and reparse(base)):
                raise PetError(tr('安全に参照できる Pet 保存先を確認してください（{0}）。', base))
            for path in sorted(base.iterdir()):
                if not path.is_dir() and built_in:
                    continue
                unsafe = reparse(path) or not path.is_dir()
                identifier = path.name
                source_id = ""
                if not unsafe:
                    manifest_path = path / "pet.json"
                    marker_path = path / MARKER
                    try:
                        unsafe = reparse(manifest_path)
                        if not unsafe:
                            manifest_id = json_object(read_small(manifest_path, META_LIMIT)).get("id")
                            if isinstance(manifest_id, str) and manifest_id.strip():
                                identifier = manifest_id
                    except (OSError, ValueError):
                        pass
                    if not built_in and not unsafe:
                        try:
                            if not reparse(marker_path):
                                marker = json_object(read_small(marker_path, META_LIMIT))
                                raw_source = marker.get("sourceId")
                                if (marker.get("schema") == 1 and marker.get("installedId") == identifier
                                        and path.name.casefold() == identifier.casefold() and isinstance(raw_source, str)):
                                    source_id = raw_source
                        except (OSError, ValueError):
                            pass
                result.append(Entry(path, identifier, source_id, built_in, unsafe))
        return result

    @contextmanager
    def locked(self):
        self.root.parent.mkdir(parents=True, exist_ok=True)
        if reparse(self.root.parent):
            raise PetError(tr('保存先の親フォルダが再解析ポイントです（{0}）。', self.root.parent))
        self.backups.mkdir(exist_ok=True)
        if reparse(self.backups):
            raise PetError(tr('バックアップ先が再解析ポイントです（{0}）。', self.backups))
        lock = self.backups / ".install.lock"
        if lock.exists() and reparse(lock):
            raise PetError(tr('インストール用ロックファイルにアクセスできません。'))
        with lock.open("a+b") as file:
            file.seek(0)
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise PetError(tr('別のコンバーターが Pet を変更中です。処理の終了後に再試行してください。')) from error
            try:
                yield
            finally:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

    def backup_path(self, identifier: str, action: str) -> Path:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        return self.backups / f"{target_id(identifier)}-{action}-{stamp}-{uuid4().hex[:8]}"

    def protect_sources(self, destination: Path, sources: tuple[Path, ...]):
        destination = destination.resolve()
        for source in (*codex_roots(), *sources):
            source = source.resolve()
            if source.is_relative_to(destination) or destination.is_relative_to(source):
                raise PetError(tr('元の Pet データを保護するため、この場所は変更できません（{0}）。', destination))

    @staticmethod
    def matching_pack(pet: Pet, entries: list[Entry], pack: Pack | None = None) -> Entry | None:
        candidates = [entry for entry in entries if not (entry.built_in or entry.unsafe)]
        if not candidates:
            return None
        pack = pack if pack is not None else prepare(pet, target_id(pet.id))
        original_id = pack.metadata["id"]
        try:
            for entry in candidates:
                pack.metadata["id"] = entry.id
                if same_content(entry, pack):
                    return entry
            return None
        finally:
            pack.metadata["id"] = original_id

    def install(self, pet: Pet, strategy="ask", approval=None, protected=()) -> Result:
        identifier = target_id(pet.id)
        pack = prepare(pet, identifier)
        with self.locked():
            entries = self.entries()
            collisions = [entry for entry in entries if entry.matches(identifier)]
            relevant = [entry for entry in entries if entry.matches(identifier) or entry.source_id == pet.id]
            same = self.matching_pack(pet, relevant, pack)
            if same:
                return Result("skipped", same.id, same.path)
            old = None
            if collisions:
                conflict = Conflict(collisions, signature(collisions))
                if strategy == "copy":
                    original_id = identifier
                    number = 2
                    while any(entry.matches(identifier) for entry in entries):
                        identifier = f"{original_id}-{number}"
                        number += 1
                    pack.metadata["id"] = identifier
                elif strategy == "overwrite" and conflict.can_overwrite and approval == conflict.signature:
                    old = collisions[0].path
                else:
                    raise conflict

            target = self.root / identifier
            sources = (*protected, pet.source.path)
            self.protect_sources(target, sources)
            if old:
                self.protect_sources(old, sources)
            self.root.mkdir(exist_ok=True)
            if reparse(self.root):
                raise PetError(tr('Pet 保存先が再解析ポイントです（{0}）。', self.root))
            backup = self.backup_path(identifier, "previous") if old else None
            with TemporaryDirectory(prefix=".pet-converter-", dir=self.root.parent) as folder:
                staging = Path(folder) / "pack"
                staging.mkdir()
                for name, data in pack.files():
                    path = staging.joinpath(*safe_parts(name))
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("xb") as file:
                        file.write(data)
                (staging / MARKER).write_bytes(json_bytes({
                    "schema": 1, "installedId": identifier, "sourceId": pet.id
                }))
                if old:
                    current = signature(collisions)
                    if current != approval:
                        raise Conflict(collisions, current)
                    old.rename(backup)
                try:
                    staging.rename(target)
                except OSError as error:
                    if backup is not None:
                        try:
                            backup.rename(old)
                        except OSError as rollback_error:
                            raise PetError(tr('元の場所への復元に失敗しました。バックアップは {0} にあります。{1}', backup, rollback_error)) from error
                    raise
            return Result("overwritten" if old else "installed", identifier, target, backup)

    def remove(self, identifier: str, protected=()) -> Result:
        with self.locked():
            entry = next((entry for entry in self.entries() if entry.id == identifier and entry.source_id), None)
            if entry is None:
                raise PetError(tr('このツールで導入した Pet が見つかりません。'))
            self.protect_sources(entry.path, protected)
            backup = self.backup_path(identifier, "removed")
            entry.path.rename(backup)
            return Result("removed", identifier, entry.path, backup)
