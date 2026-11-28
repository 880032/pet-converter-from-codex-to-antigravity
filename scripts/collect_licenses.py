"""Copy the license texts for the components shipped in the frozen bundle."""

from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys


def copy_distribution_notices(name: str, destination: Path):
    package = distribution(name)
    files = [path for path in package.files or ()
             if path.name.lower().startswith(("license", "copying", "notice"))
             and (path.parts[0].lower().endswith(".dist-info") or path.parts[0] == "PyInstaller")]
    if not files:
        raise FileNotFoundError(f"No license texts were found for {name}.")
    for path in files:
        source = package.locate_file(path)
        if source.is_file():
            target = destination.joinpath(name, *path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)


def main(destination: Path):
    python = Path(sys.base_prefix)
    shutil.copyfile(python / "LICENSE.txt", destination / "CPython.txt")
    tk_license = next((python / "tcl").glob("tk*/license.terms"))
    shutil.copyfile(tk_license, destination / "Tcl-Tk.txt")
    for component in ("Pillow", "PyInstaller"):
        copy_distribution_notices(component, destination)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
