# Pet Converter from Codex to Antigravity

[日本語](README.ja.md) · [Download from GitHub Releases](https://github.com/880032/pet-converter-from-codex-to-antigravity/releases/latest)

A free Windows 11 x64 desktop app that converts Codex Pets into custom packs for Wlaeg Antigravity Pet. This independent third-party project is unaffiliated with OpenAI, Google, and Wlaeg.

![English converter GUI with an original demonstration pet](docs/screenshot.png)

## Features and compatibility

- English and Japanese UI, selected from Windows on first launch and changeable from the language picker. The app remembers your choice.
- Detect Codex Pets under `%USERPROFILE%\.codex\pets` and `%CODEX_HOME%\pets`. Add a pet folder or a ZIP by dragging it into the window or using a file picker.
- Preview animation, search pets, install one or many, export a Wlaeg ZIP, and remove pets previously installed by the converter. Identical packs are skipped. Conflicting IDs offer a new ID or a backed-up replacement when available.
- Input supports Codex v1 (1536 × 1872, 8 × 9) and v2 (1536 × 2288, 8 × 11), with `pet.json` and a supported sprite image such as WebP or PNG. Output is a Wlaeg v3 pack with a 1536 × 2288 RGBA PNG. Missing v1 look rows use Wlaeg's fallback. Pet attribution and license files are retained.

## Install on Windows 11 x64

1. Download the Windows x64 ZIP from [GitHub Releases](https://github.com/880032/pet-converter-from-codex-to-antigravity/releases/latest).
2. Extract the entire ZIP into a folder you can write to, such as Documents.
3. Double-click `Pet Converter from Codex to Antigravity.exe`. The Python runtime is included. To add a desktop shortcut, run `install.ps1` in the extracted folder using PowerShell.

Install [Wlaeg Antigravity Pet](https://github.com/Wlaeg/antigravity-pet) on the PC that will display the converted pets. Conversion and ZIP export also work on a PC without Wlaeg installed. The app can use a running overlay or the standard Wlaeg plugin folder. Open **Settings** to choose a custom location manually.

## Use the converter

1. Select a pet and pick an animation to preview it.
2. Choose **Install selected**, **Install checked**, or **Install all**. The default destination is `%USERPROFILE%\.antigravity-pet\pets`.
3. Select the pet in Wlaeg's settings. Use **Reload Antigravity Pet** if the list needs refreshing.
4. To move a pet to another PC, choose **Export Wlaeg ZIP** and import that ZIP in Wlaeg's settings on the other PC.

## Update and uninstall

Download and extract the next release into a fresh folder. Run its `install.ps1` again if you use the desktop shortcut. Preferences are saved in `%LOCALAPPDATA%\PetConverterFromCodexToAntigravity\settings.json`.

To uninstall the converter, close it and delete its extracted folder and desktop shortcut. Delete its preferences folder if you also want to reset settings. Use **Remove installed pet** before uninstalling if you want the converter to move one of its installed pets to backups. The default backups are in `%USERPROFILE%\.antigravity-pet\converter-backups`.

## Set up from source and build

On Windows 11 x64, clone the repository or extract the source ZIP. Run these commands from its root in PowerShell:

```powershell
.\install.ps1
.\build.ps1
```

`install.ps1` provisions the pinned Python 3.13 x64 distribution, creates an isolated virtual environment, installs Pillow and updates the desktop shortcut. `build.ps1` uses pinned build dependencies and creates the portable ZIP and its SHA-256 file under `dist/`. Both accept `-Python` with a path to an existing Windows x64 CPython 3.13 with Tk. Re-running either script reuses the environment. The bootstrap verifies the pinned Python archive's SHA-256.

To run the converter and GUI tests from a source setup:

```powershell
$env:VERIFY_WINDOWS_GUI = '1'
& .\.build\venv\Scripts\python.exe -B -m unittest discover -s tests -v
```

## Troubleshooting

- **No Codex Pets found.** Use **Settings** to specify the folder that contains the pet directories. For a single pack, add its `pet.json` folder or ZIP directly.
- **Wlaeg cannot be located.** Select its `AntigravityPet.exe` in **Settings**. If you specify a custom destination, use the directory the Wlaeg instance actually reads. The standard overlay reads `%USERPROFILE%\.antigravity-pet\pets`.
- **A pet is missing in Wlaeg.** Check **Activity log**, reload the Wlaeg overlay, and select the pet from its settings. For moves between PCs, import the converter's exported ZIP in Wlaeg.
- **The shortcut points to an old folder.** Run `install.ps1` from the current location. You can always launch the executable directly from the extracted folder.
- **Verify the ZIP.** Run `Get-FileHash -Algorithm SHA256 <downloaded-zip>` and compare the result with the published `.sha256` file.

## License and related projects

MIT for the converter code and original assets. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).

- [Wlaeg Antigravity Pet](https://github.com/Wlaeg/antigravity-pet)
- [Codex Pets gallery](https://codex-pets.net/)
