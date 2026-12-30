"""Builds dist/ClickWizard, which runs without Python: .venv/Scripts/python packaging/build.py"""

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
