"""Pixel-preserving atlas conversion and Wlaeg-compatible ZIPs."""

from dataclasses import dataclass
from io import BytesIO
import json
import os
from pathlib import Path
import re
import struct
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from .i18n import tr

from .source import DOS_NAMES, IMAGE_KEYS, Pet, SIZES, atlas_row

SHEET = "spritesheet.png"
TARGET_VERSION = 3
COLOR_FIELDS = ("icc_profile", "srgb", "gamma", "chromaticity")
ALIASES = {"fox", "astro", "cat", "ghost", "shiba", "dragon", "android", "bugdroid", "dash", "flutter"}
ACTIONS = (
    ("待機", 0, 240), ("右へ移動", 1, 160), ("左へ移動", 2, 160),
    ("手を振る", 3, 160), ("ジャンプ", 4, 160), ("エラー", 5, 160),
    ("入力待ち", 6, 160), ("作業中", 7, 160), ("完了", 8, 160),
    ("バックグラウンド作業", 0, 160), ("視線方向", 9, 160),
)


def target_id(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", value.strip().lower()).strip("-")[:80]
    if not cleaned or cleaned in ALIASES or DOS_NAMES.fullmatch(cleaned):
        return f"codex-{cleaned or 'pet'}"
    return cleaned


def target_atlas(pet: Pet) -> Image.Image:
    original = pet.open_image()
    if pet.version == 2:
        return original
    atlas = Image.new("RGBA", SIZES[2])
    # Paste without a mask to copy all four channels, including hidden RGB.
    atlas.paste(original, (0, 0))
    atlas.info.update((name, original.info[name]) for name in COLOR_FIELDS if name in original.info)
    # Wlaeg disables eye tracking when fewer than eight look cells are present.
    return atlas


def preview_frames(atlas: Image.Image, row: int) -> tuple[list[Image.Image], str]:
    if row == 9:
        frames = atlas_row(atlas, 9) + atlas_row(atlas, 10)
        if len(frames) >= 8:
            return frames, ""
        return atlas_row(atlas, 0), tr('視線行がないため待機を再生')
    frames = atlas_row(atlas, row)
    if frames:
        return frames, ""
    if row == 2:
        right = atlas_row(atlas, 1)
        return [ImageOps.mirror(frame) for frame in (right or atlas_row(atlas, 0))], (
            tr('右移動を左右反転して再生') if right else tr('待機を左右反転して再生')
        )
    return atlas_row(atlas, 0), tr('待機フレームを再生')


def json_bytes(metadata: dict) -> bytes:
    return (json.dumps(metadata, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def png_color_info(atlas: Image.Image) -> PngInfo:
    chunks = PngInfo()
    color = atlas.info
    if "srgb" in color and not color.get("icc_profile"):
        chunks.add(b"sRGB", bytes([color["srgb"]]))
    if "gamma" in color:
        chunks.add(b"gAMA", struct.pack(">I", round(color["gamma"] * 100000)))
    if "chromaticity" in color:
        chunks.add(b"cHRM", struct.pack(">8I", *(round(value * 100000) for value in color["chromaticity"])))
    return chunks


@dataclass
class Pack:
    metadata: dict
    atlas: Image.Image
    assets: dict[str, bytes]

    def files(self):
        yield "pet.json", json_bytes(self.metadata)
        with BytesIO() as buffer:
            self.atlas.save(buffer, format="PNG", compress_level=3, pnginfo=png_color_info(self.atlas),
                            icc_profile=self.atlas.info.get("icc_profile"))
            yield SHEET, buffer.getvalue()
        yield from self.assets.items()


def prepare(pet: Pet, identifier: str) -> Pack:
    metadata = pet.metadata.copy()
    for key in IMAGE_KEYS:
        metadata.pop(key, None)
    if "description" in metadata:
        metadata["description"] = pet.description
    metadata.update(id=identifier, spriteVersionNumber=TARGET_VERSION, spritesheetPath=SHEET)
    return Pack(metadata, target_atlas(pet), pet.assets)


def export_zip(pet: Pet, destination: Path, identifier: str | None = None) -> None:
    identifier = target_id(identifier or pet.id)
    destination = destination.resolve()
    if destination == pet.source.path or (
        not pet.source.member and destination.is_relative_to(pet.source.path)
    ):
        raise ValueError(tr('元の Pet フォルダや ZIP には書き込めません。別の保存先を選んでください。'))
    pack = prepare(pet, identifier)
    with NamedTemporaryFile(dir=destination.parent, prefix=".pet-export-", delete=False) as staging:
        temporary = Path(staging.name)
    try:
        with ZipFile(temporary, "w") as archive:
            for name, data in pack.files():
                archive.writestr(f"{identifier}/{name}", data, compress_type=ZIP_DEFLATED)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
