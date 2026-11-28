"""The local bridge provided by the Wlaeg Windows overlay."""

from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import time

from .i18n import tr

from .source import PetError, profile


def plugin_directory() -> Path:
    return profile() / ".gemini" / "config" / "plugins" / "antigravity-pet"


def overlay_executable(override: str = "") -> Path:
    if override:
        return Path(override)
    candidates = [
        plugin_directory() / "app" / "AntigravityPet.exe",
        plugin_directory() / "AntigravityPet.exe",
    ]
    try:
        from .windows import process_image
        image = process_image(health().get("hwnd", 0))
    except (PetError, OSError, ValueError, HTTPException):
        image = None
    if image and image.name.casefold() == "antigravitypet.exe" and image.is_file():
        return image
    return next((path for path in candidates if path.is_file()), candidates[0])


def bundled_pets(executable: Path) -> Path:
    folder = executable.parent
    return (folder.parent if folder.name.casefold() == "app" else folder) / "pets"


def request(path: str, payload: dict | None = None) -> dict:
    connection = HTTPConnection("127.0.0.1", 47821, timeout=1.5)
    try:
        if payload is None:
            connection.request("GET", path)
        else:
            connection.request("POST", path, body=json.dumps(payload), headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise PetError(tr('Wlaeg 版のローカル API が HTTP {0} を返しました。', response.status))
        result = json.loads(response.read(2 * 1024 * 1024))
        if not isinstance(result, dict) or result.get("ok") is not True:
            raise PetError(tr('Wlaeg 版のローカル API の応答を確認できませんでした。'))
        return result
    finally:
        connection.close()


def health() -> dict:
    result = request("/health")
    if result.get("running") is not True or not isinstance(result.get("availablePets"), list):
        raise PetError(tr('ポート 47821 で Wlaeg 版 Antigravity Pet を確認できませんでした。'))
    return result


def launch_overlay(executable: Path | None = None) -> None:
    executable = executable if executable is not None else overlay_executable()
    if not executable.is_file():
        raise PetError(tr('Wlaeg 版の実行ファイルが見つかりません。先に本体を導入してください。\n{0}', executable))
    os.startfile(executable, cwd=executable.parent)


def reload_pets(start_if_stopped: bool = False, expected: dict[str, bool] | None = None,
                executable: Path | None = None) -> dict | None:
    try:
        health()
    except (ConnectionError, TimeoutError, HTTPException):
        if not start_if_stopped:
            return None
        launch_overlay(executable)
        for _ in range(25):
            time.sleep(0.2)
            try:
                health()
                break
            except (ConnectionError, TimeoutError, HTTPException):
                continue
        else:
            raise PetError(tr('Antigravity Pet の起動を確認できません。デスクトップで本体を起動して再試行してください。'))
    request("/reload", {})
    for _ in range(20):
        time.sleep(0.1)
        result = health()
        available = {item["id"] for item in result["availablePets"]}
        if all((identifier in available) == exists for identifier, exists in (expected or {}).items()):
            return result
    raise PetError(tr('再読み込み後のキャラクター一覧に変更を確認できませんでした。'))
