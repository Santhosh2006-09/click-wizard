"""Builds dist/ClickWizard, which runs without Python, and a zip of it: .venv/Scripts/python packaging/build.py"""

import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

import PyInstaller.__main__

from screentutor import look

here = Path(__file__).parent
work = here.parent / "build"
work.mkdir(exist_ok=True)
icon = work / "click-wizard.ico"
look.pointer(look.HIGHLIGHT, 256).save(icon, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])
PyInstaller.__main__.run([
    str(here / "click_wizard.py"), "--name", "ClickWizard", "--windowed", "--noconfirm", "--log-level", "WARN",
    "--icon", str(icon), "--distpath", str(here.parent / "dist"), "--workpath", str(work), "--specpath", str(work),
    "--paths", str(here.parent), "--collect-submodules", "screentutor", "--exclude-module", "pytest", "--exclude-module", "setuptools",
])


def licences():
    """The licences of everything packed with the app, which ask to be passed on."""
    yield "Python (includes Tcl/Tk, OpenSSL and others)", (Path(sys.base_prefix) / "LICENSE.txt").read_text("utf-8")
    for package in sorted(distributions(), key=lambda d: d.name.lower()):
        if package.name.lower() in ("screen-tutor", "pytest", "pip", "setuptools", "iniconfig", "pluggy", "pygments"):
            continue
        texts = [file.locate().read_text("utf-8", "replace") for file in package.files or []
                 if file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))
                 and ".dist-info" in str(file)]
        yield f"{package.name} {package.version}", "\n\n".join(texts) or f"Licence: {package.metadata.get('License')}"


app = here.parent / "dist" / "ClickWizard"
text = "\n\n".join(f"{'=' * 78}\n{name}\n{'=' * 78}\n\n{words.strip()}" for name, words in licences())
(app / "LICENSES.txt").write_text("Click Wizard includes this software by others.\n\n" + text, "utf-8")
print(shutil.make_archive(str(app.parent / "ClickWizard-Windows"), "zip", app.parent, app.name))
