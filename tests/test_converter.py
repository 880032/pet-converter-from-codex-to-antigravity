from dataclasses import replace
import hashlib
from io import BytesIO
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image, ImageOps
from PIL.PngImagePlugin import PngInfo

from pet_converter.conversion import export_zip, json_bytes, prepare, preview_frames, target_atlas, target_id
from pet_converter.install import Conflict, InstallStore, MARKER
from pet_converter.source import PetError, atlas_row, codex_roots, discover, load_folder, load_zip


def write_pet(directory, *, version=1, identifier="sample", filename="images/atlas.webp"):
    directory.mkdir(parents=True)
    suffix = Path(filename).suffix.casefold()
    atlas = Image.new("RGBA", (1536, 1872 if version == 1 else 2288))
    for row, col, color in ((0, 0, (5, 9, 91, 255)), (0, 2, (14, 88, 7, 110)),
                            (1, 0, (100, 80, 59, 200)), (2, 0, (15, 6, 51, 8)),
                            (5, 4, (10, 49, 64, 55)), (8, 1, (222, 12, 15, 1))):
        atlas.putpixel((192 * col + 32, 208 * row + 68), color)
    if version == 2:
        for index in range(16):
            atlas.putpixel(((index % 8) * 192 + 16, (9 + index // 8) * 208 + 15), (index, 40, 88, 70))
    atlas.putpixel((13, 50), (41, 10, 102, 0))
    image_file = directory / filename
    image_file.parent.mkdir(parents=True, exist_ok=True)
    atlas.save(image_file, **({"lossless": True, "exact": True} if suffix == ".webp" else {}))
    (directory / "pet.json").write_bytes(json_bytes({
        "id": identifier, "displayName": "テスト Pet", "description": "説明",
        "spriteVersionNumber": version, "spritesheetPath": filename,
        "author": {"name": "Sample Creator"}, "license": "MIT", "sounds": {"ready": "sounds/ready.wav"}
    }))
    (directory / "LICENSE.txt").write_bytes(b"MIT license text")
    (directory / "sounds").mkdir()
    (directory / "sounds" / "ready.wav").write_bytes(b"RIFF audio fixture")
    return atlas


class ConverterTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = InstallStore(self.root / "wlaeg" / "pets", self.root / "built-ins")

    def test_v1_preserves_all_channels_and_uses_wlaeg_fallback(self):
        source = self.root / "v1"
        write_pet(source)
        pet = load_folder(source)
        original = pet.open_image()
        self.assertEqual((pet.version, pet.image_format, original.size), (1, "WEBP", (1536, 1872)))
        self.assertEqual(original.getpixel((13, 50)), (41, 10, 102, 0))
        pack = prepare(pet, pet.id)
        self.assertEqual(pack.metadata["spriteVersionNumber"], 3)
        self.assertEqual(pack.metadata["spritesheetPath"], "spritesheet.png")
        self.assertEqual(pack.metadata["author"], {"name": "Sample Creator"})
        self.assertEqual(pack.metadata["license"], "MIT")
        self.assertEqual(pack.assets["LICENSE.txt"], b"MIT license text")
        self.assertEqual(pack.assets["sounds/ready.wav"], b"RIFF audio fixture")
        with Image.open(BytesIO(dict(pack.files())["spritesheet.png"])) as converted:
            self.assertEqual((converted.mode, converted.size), ("RGBA", (1536, 2288)))
            self.assertEqual(original.tobytes(), converted.crop((0, 0, 1536, 1872)).tobytes())
            self.assertIsNone(converted.crop((0, 1872, 1536, 2288)).getbbox())
            self.assertEqual(len(atlas_row(converted, 0)), 2)
            self.assertEqual(preview_frames(converted, 2)[0][0].tobytes(),
                             ImageOps.mirror(atlas_row(converted, 1)[0]).tobytes())
            for row in (6, 7, 8, 9):
                self.assertEqual(preview_frames(converted, row)[0][0].tobytes(),
                                 atlas_row(converted, 0)[0].tobytes())

    def test_v2_preserves_full_png_and_eye_tracking(self):
        source = self.root / "v2"
        original = write_pet(source, version=2, filename="spritesheet.png")
        color = PngInfo()
        color.add(b"gAMA", struct.pack(">I", 45455))
        color.add(b"sRGB", b"\x00")
        original.save(source / "spritesheet.png", pnginfo=color)
        pet = load_folder(source)
        self.assertEqual((pet.version, pet.image_format), (2, "PNG"))
        atlas = target_atlas(pet)
        self.assertEqual(atlas.tobytes(), original.tobytes())
        frames, fallback = preview_frames(atlas, 9)
        self.assertEqual(fallback, "")
        self.assertEqual([frame.getpixel((16, 15))[0] for frame in frames], list(range(16)))
        with Image.open(BytesIO(dict(prepare(pet, pet.id).files())["spritesheet.png"])) as png:
            self.assertEqual(png.info["gamma"], 0.45455)
            self.assertEqual(png.info["srgb"], 0)

    def test_discovery_checks_codex_home_and_normal_profile(self):
        app_home = self.root / "codex-home"
        actual_profile = self.root / "profile"
        write_pet(app_home / "pets" / "one", identifier="one")
        write_pet(actual_profile / ".codex" / "pets" / "two", identifier="two", version=2)
        with patch.dict(os.environ, {"CODEX_HOME": str(app_home), "USERPROFILE": str(actual_profile)}):
            self.assertEqual(len(codex_roots()), 2)
            pets, errors = discover([app_home / "pets" / "one"])
        self.assertEqual(errors, [])
        self.assertEqual([pet.id for pet in pets], ["one", "two"])

    def test_zip_export_round_trip_and_original_files(self):
        source = self.root / "original"
        write_pet(source, identifier="Sample ID", version=2)
        before = {file: hashlib.sha256(file.read_bytes()).hexdigest() for file in source.rglob("*") if file.is_file()}
        pet = load_folder(source)
        zip_path = self.root / "packed.zip"
        export_zip(pet, zip_path)
        self.assertEqual(load_zip(zip_path)[0].id, "sample-id")
        with ZipFile(zip_path) as archive:
            self.assertEqual(set(archive.namelist()), {
                "sample-id/pet.json", "sample-id/spritesheet.png",
                "sample-id/LICENSE.txt", "sample-id/sounds/ready.wav"
            })
        self.store.install(pet)
        self.assertEqual(before, {file: hashlib.sha256(file.read_bytes()).hexdigest() for file in before})
        with self.assertRaises(ValueError):
            export_zip(pet, source / "unsafe.zip")

    def test_zip_handles_nested_and_root_manifests(self):
        source = self.root / "original"
        write_pet(source)
        zip_path = self.root / "nested.zip"
        with ZipFile(zip_path, "w") as archive:
            for file in source.rglob("*"):
                if file.is_file():
                    archive.write(file, file.relative_to(source).as_posix())
                    archive.write(file, f"parent/second/{file.relative_to(source).as_posix()}")
        pets = load_zip(zip_path)
        self.assertEqual([pet.source.member for pet in pets], ["pet.json", "parent/second/pet.json"])
        self.assertTrue(all(set(pet.assets) == {"LICENSE.txt", "sounds/ready.wav"} for pet in pets))

    def test_zip_rejects_traversal_and_reports_bad_archive(self):
        path = self.root / "unsafe.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("../pet.json", b"{}")
        with self.assertRaises(PetError):
            load_zip(path)
        path.write_bytes(b"invalid archive")
        self.assertEqual(len(discover([path], roots=[])[1]), 1)

    def test_batch_duplicates_copy_overwrite_and_removal(self):
        first = self.root / "first"
        second = self.root / "second"
        write_pet(first, identifier="test-one")
        write_pet(second, identifier="test-two")
        pets, errors = discover([first, second], roots=[])
        self.assertFalse(errors)
        installed = [self.store.install(pet) for pet in pets]
        self.assertEqual([result.action for result in installed], ["installed", "installed"])
        self.assertEqual([self.store.install(pet).action for pet in pets], ["skipped", "skipped"])
        changed = replace(pets[0], metadata={**pets[0].metadata, "description": "changed"})
        original_png = (installed[0].path / "spritesheet.png").read_bytes()
        with self.assertRaises(Conflict):
            self.store.install(changed)
        extra = self.store.install(changed, "copy")
        self.assertEqual(extra.identifier, "test-one-2")
        self.assertEqual(self.store.install(changed).identifier, extra.identifier)
        self.store.remove(extra.identifier)
        with self.assertRaises(Conflict) as conflict:
            self.store.install(changed)
        result = self.store.install(changed, "overwrite", conflict.exception.signature)
        self.assertEqual(result.action, "overwritten")
        self.assertEqual((result.backup / "spritesheet.png").read_bytes(), original_png)
        self.assertEqual(self.store.install(changed).action, "skipped")
        self.assertTrue((result.path / MARKER).is_file())
        removed = self.store.remove(result.identifier)
        self.assertFalse(result.path.exists())
        self.assertTrue((removed.backup / "pet.json").is_file())
        with self.assertRaises(PetError):
            self.store.remove(result.identifier)

    def test_rollback_on_failed_publish(self):
        source = self.root / "source"
        write_pet(source)
        pet = load_folder(source)
        existing = self.store.install(pet)
        changed = replace(pet, metadata={**pet.metadata, "displayName": "変更後"})
        with self.assertRaises(Conflict) as conflict:
            self.store.install(changed)
        rename = Path.rename

        def fail_once(path, destination):
            if path.name == "pack":
                raise OSError("simulated staging error")
            return rename(path, destination)

        with patch.object(Path, "rename", fail_once), self.assertRaisesRegex(OSError, "simulated"):
            self.store.install(changed, "overwrite", conflict.exception.signature)
        self.assertTrue(existing.path.exists())
        self.assertEqual(self.store.install(pet).action, "skipped")
        self.assertFalse(any(existing.path.parent.parent.glob(".pet-converter-*")))

    def test_built_in_collision_and_reserved_ids(self):
        source = self.root / "source"
        write_pet(source, identifier="cyber-fox")
        pet = load_folder(source)
        built_in = self.store.built_ins / "cyber-fox"
        write_pet(built_in, identifier="cyber-fox")
        with self.assertRaises(Conflict) as conflict:
            self.store.install(pet)
        self.assertFalse(conflict.exception.can_overwrite)
        self.assertEqual(self.store.install(pet, "copy").identifier, "cyber-fox-2")
        self.assertTrue((built_in / "pet.json").is_file())
        self.assertEqual(target_id("aux"), "codex-aux")
        self.assertEqual(target_id("fox"), "codex-fox")

    @skipUnless(os.environ.get("VERIFY_LOCAL_CODEX_PETS") == "1", "実機確認は環境変数で有効化")
    def test_installed_codex_pets_round_trip_read_only(self):
        paths = [file for root in codex_roots() if root.is_dir() for file in root.rglob("*") if file.is_file()]
        before = {file: hashlib.sha256(file.read_bytes()).hexdigest() for file in paths}
        pets, errors = discover()
        self.assertTrue(pets)
        self.assertFalse(errors)
        for pet in sorted(pets, key=lambda item: item.id not in ("malfoy", "clawd")):
            with self.subTest(pet=pet.id):
                installed = self.store.install(pet, "copy")
                width, height = pet.open_image().size
                with Image.open(installed.path / "spritesheet.png") as png:
                    self.assertEqual(png.mode, "RGBA")
                    self.assertEqual(png.crop((0, 0, width, height)).tobytes(), pet.open_image().tobytes())
                self.assertEqual(self.store.install(pet).action, "skipped")
                if pet.id == "malfoy" and pet.version == 2:
                    self.check_malfoy_v1(pet)
        self.assertEqual(before, {file: hashlib.sha256(file.read_bytes()).hexdigest() for file in paths})

    def check_malfoy_v1(self, pet):
        directory = self.root / "malfoy-v1-fixture"
        directory.mkdir()
        original = pet.open_image().crop((0, 0, 1536, 1872))
        original.save(directory / "spritesheet.png")
        (directory / "pet.json").write_bytes(json_bytes({
            "id": "malfoy-v1-fixture", "displayName": pet.name, "spritesheetPath": "spritesheet.png",
            "spriteVersionNumber": 1
        }))
        result = self.store.install(load_folder(directory))
        with Image.open(result.path / "spritesheet.png") as png:
            self.assertEqual(png.crop((0, 0, 1536, 1872)).tobytes(), original.tobytes())
            self.assertIsNone(png.crop((0, 1872, 1536, 2288)).getbbox())
