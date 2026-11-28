"""Read-only Codex folder and ZIP input."""

from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile

from PIL import Image

from .i18n import tr

CELL = (192, 208)
SIZES = {1: (1536, 1872), 2: (1536, 2288)}
META_LIMIT = 256 * 1024
FILE_LIMIT = 32 * 1024 * 1024
ARCHIVE_LIMIT = 256 * 1024 * 1024
DOS_NAMES = re.compile(r"CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]", re.I)
ATTRIBUTION = re.compile(r"(?:LICENSE|LICENCE|COPYING|COPYRIGHT|NOTICE|AUTHORS?|ATTRIBUTION|CREDITS|README)(?:[._ -].*)?", re.I)
IMAGE_KEYS = ("spritesheetPath", "spriteSheetPath", "spritesheet", "spriteSheet", "imagePath", "image")


class PetError(ValueError):
    """A validation or conversion error suitable for display in the GUI."""


def profile() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home())


def codex_roots(extra: Path | None = None) -> list[Path]:
    custom = os.environ.get("CODEX_HOME")
    roots = [Path(custom).expanduser() / "pets"] if custom else []
    roots.append(profile() / ".codex" / "pets")
    if extra is not None:
        roots.insert(0, extra)
    return list(dict.fromkeys(path.resolve() for path in roots))


def safe_parts(value: str) -> tuple[str, ...]:
    if not isinstance(value, str):
        raise PetError(tr('相対パスには文字列を指定してください。'))
    parts = tuple(value.replace("\\", "/").split("/"))
    if any(
        not part or part in (".", "..") or part.endswith((" ", "."))
        or re.search(r'[<>:"|?*\x00-\x1f]', part)
        or DOS_NAMES.fullmatch(part.split(".")[0].rstrip(" "))
        for part in parts
    ):
        raise PetError(tr('使用できない相対パスです（{0!r}）。', value))
    return parts


def read_small(path: Path, limit: int = FILE_LIMIT) -> bytes:
    with path.open("rb") as file:
        data = file.read(limit + 1)
    if len(data) > limit:
        raise PetError(tr('ファイルサイズの上限を超えています（{0}）。', path.name))
    return data


def json_object(data: bytes) -> dict:
    def reject_constant(value):
        raise PetError(tr('JSON に使用できない数値です（{0}）。', value))

    obj = json.loads(data.decode("utf-8-sig"), parse_constant=reject_constant)
    if not isinstance(obj, dict):
        raise PetError(tr('pet.json は JSON オブジェクトである必要があります。'))
    return obj


def folder_asset(root: Path, relative: str) -> Path:
    path = root.joinpath(*safe_parts(relative)).resolve()
    if not path.is_relative_to(root):
        raise PetError(tr('Pet フォルダ外への参照です（{0}）。', relative))
    return path


@dataclass(frozen=True)
class Source:
    path: Path
    member: str = ""

    def label(self) -> str:
        return f"{self.path} ▸ {self.member}" if self.member else str(self.path)


@dataclass
class Pet:
    source: Source
    metadata: dict
    image_bytes: bytes
    thumbnail: Image.Image
    image_format: str
    version: int
    assets: dict[str, bytes]

    @property
    def id(self) -> str:
        return self.metadata["id"]

    @property
    def name(self) -> str:
        return self.metadata["displayName"]

    @property
    def description(self) -> str:
        return str(self.metadata.get("description") or "")

    def open_image(self) -> Image.Image:
        with Image.open(BytesIO(self.image_bytes)) as image:
            return image.convert("RGBA")


def cell(atlas: Image.Image, row: int, col: int) -> Image.Image:
    w, h = CELL
    return atlas.crop((col * w, row * h, (col + 1) * w, (row + 1) * h))


def atlas_row(atlas: Image.Image, row: int) -> list[Image.Image]:
    if row >= atlas.height // CELL[1]:
        return []
    frames = [cell(atlas, row, col) for col in range(8)]
    # The Wlaeg WPF loader considers a cell visible if any alpha exceeds 8.
    return [frame for frame in frames if frame.getchannel("A").getextrema()[1] > 8]


def load_pet(source: Source, read, files: list[str]) -> Pet:
    manifest = json_object(read("pet.json", META_LIMIT))
    identifier = manifest.get("id")
    if not isinstance(identifier, str) or not identifier.strip():
        raise PetError(tr('pet.json に Pet の ID がありません。'))
    name = manifest.get("displayName") or manifest.get("name") or identifier
    if not isinstance(name, str):
        raise PetError(tr('Pet の表示名には文字列を指定してください。'))
    manifest["displayName"] = name
    references = [manifest[key] for key in IMAGE_KEYS if manifest.get(key)]
    names = references + ["spritesheet.webp", "spritesheet.png"]
    for candidate in dict.fromkeys(item for item in names if isinstance(item, str)):
        try:
            image_bytes = read(candidate, FILE_LIMIT)
            break
        except FileNotFoundError:
            continue
    else:
        raise PetError(tr('スプライト画像が見つかりません。'))
    with Image.open(BytesIO(image_bytes)) as image:
        version = next((v for v, size in SIZES.items() if size == image.size), None)
        if version is None:
            raise PetError(tr('対応外のスプライト解像度です（{0} × {1} px）。', image.width, image.height))
        if getattr(image, "n_frames", 1) != 1:
            raise PetError(tr('1 枚のスプライトシート画像を指定してください。'))
        original_format = image.format or tr('不明')
        rgba = image.convert("RGBA")
    idle = atlas_row(rgba, 0)
    if not idle:
        raise PetError(tr('待機行に Wlaeg 版で描画できるコマがありません。'))
    assets = {}
    total = 0
    for filename in files:
        parts = safe_parts(filename)
        if ATTRIBUTION.fullmatch(parts[-1]):
            assets[filename] = read(filename, 2 * 1024 * 1024)
            total += len(assets[filename])
            if total > FILE_LIMIT:
                raise PetError(tr('作者・ライセンス資料の合計サイズの上限を超えています。'))
    sounds = manifest.get("sounds")
    if isinstance(sounds, dict):
        sound_paths = {}
        for state, value in sounds.items():
            filename = "/".join(safe_parts(value))
            if Path(filename).suffix.lower() != ".wav":
                raise PetError(tr('音声ファイルには WAV を指定してください（{0}）。', filename))
            if filename not in assets:
                assets[filename] = read(filename, FILE_LIMIT)
                total += len(assets[filename])
            if total > FILE_LIMIT:
                raise PetError(tr('追加ファイルの合計サイズの上限を超えています。'))
            sound_paths[state] = filename
        manifest["sounds"] = sound_paths
    return Pet(source, manifest, image_bytes, idle[0], original_format, version, assets)


def load_folder(path: Path) -> Pet:
    root = path.resolve()
    if not (root / "pet.json").is_file():
        raise PetError(tr('pet.json が見つかりません（{0}）。', root))

    def read(relative, limit):
        return read_small(folder_asset(root, relative), limit)

    docs = []
    for current, folders, files in os.walk(root):
        folders[:] = [name for name in folders if not name.startswith(".")
                      and not getattr((Path(current) / name).lstat(), "st_file_attributes", 0) & 0x400
                      and not (Path(current) / name).is_symlink()]
        for name in files:
            if ATTRIBUTION.fullmatch(name):
                docs.append((Path(current) / name).relative_to(root).as_posix())
    return load_pet(Source(root), read, docs)


def load_zip(path: Path) -> list[Pet]:
    path = path.resolve()
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > 4096 or sum(entry.file_size for entry in entries) > ARCHIVE_LIMIT:
            raise PetError(tr('ZIP の展開サイズまたはファイル数の上限を超えています。'))
        index = {}
        seen = set()
        for entry in entries:
            name = entry.filename.replace("\\", "/")
            parts = safe_parts(name.rstrip("/") if name.endswith("/") else name)
            if parts[0] == "__MACOSX":
                continue
            key = "/".join(parts).casefold()
            mode = stat.S_IFMT(entry.external_attr >> 16)
            if key in seen or mode not in (0, stat.S_IFDIR, stat.S_IFREG):
                raise PetError(tr('安全に読み込めない ZIP 項目です（{0}）。', name))
            seen.add(key)
            if not name.endswith("/"):
                index[key] = ("/".join(parts), entry)

        manifests = [name for key, (name, _) in index.items() if key.split("/")[-1] == "pet.json"]
        if not manifests:
            raise PetError(tr('ZIP 内に pet.json が見つかりません。'))
        pets = []
        for name in manifests:
            prefix = name[:-len("pet.json")]
            prefix_key = prefix.casefold()

            def read(relative, limit):
                key = (prefix + "/".join(safe_parts(relative))).casefold()
                if key not in index:
                    raise FileNotFoundError(relative)
                _, info = index[key]
                if info.file_size > limit:
                    raise PetError(tr('ZIP 内のファイルが大きすぎます（{0}）。', relative))
                with archive.open(info) as file:
                    data = file.read(limit + 1)
                if len(data) > limit:
                    raise PetError(tr('ZIP 内のファイルが大きすぎます（{0}）。', relative))
                return data

            child_prefixes = [other[:-len("pet.json")].casefold() for other in manifests
                              if other != name and other.casefold().startswith(prefix_key)]
            files = [original[len(prefix):] for key, (original, _) in index.items()
                     if key.startswith(prefix_key) and not any(key.startswith(child) for child in child_prefixes)]
            pets.append(load_pet(Source(path, name), read, files))
    return pets


def load_path(path: Path) -> list[Pet]:
    if path.is_dir():
        return [load_folder(path)]
    if path.suffix.lower() == ".zip":
        return load_zip(path)
    raise PetError(tr('Pet フォルダまたは ZIP ファイルを指定してください。'))


def discover(inputs=(), roots=None) -> tuple[list[Pet], list[str]]:
    paths = list(inputs)
    errors = []
    for root in codex_roots() if roots is None else roots:
        try:
            paths.extend(path for path in root.iterdir() if (path / "pet.json").is_file())
        except FileNotFoundError:
            continue
        except OSError as error:
            errors.append(f"{root} — {error}")
    pets = {}
    for path in dict.fromkeys(paths):
        try:
            pets.update((pet.source, pet) for pet in load_path(path))
        except (BadZipFile, ValueError, OSError, RuntimeError, OverflowError, TypeError, RecursionError) as error:
            errors.append(f"{path.name} — {error}")
    return sorted(pets.values(), key=lambda pet: (pet.name.casefold(), pet.id)), errors
