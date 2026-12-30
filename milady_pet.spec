# PyInstaller recipe: MiladyPet.app on macOS, one MiladyPet file on Linux.
import os, sys
from PIL import Image

sprite = Image.open("sprites/open.png").convert("RGBA")
icon = Image.new("RGBA", (875, 875)); icon.paste(sprite, ((875 - sprite.width) // 2, 0))
os.makedirs("build", exist_ok=True); icon.resize((512, 512)).save("build/icon.png")

a = Analysis(["milady_pet.py"], datas=[("sprites/*.png", "sprites")],
             excludes=["tkinter", "PIL", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"])
pyz = PYZ(a.pure)
if sys.platform == "darwin":
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name="MiladyPet", console=False)
    files = COLLECT(exe, a.binaries, a.datas, name="MiladyPet")
    app = BUNDLE(files, name="MiladyPet.app", icon="build/icon.png", bundle_identifier="io.github.luwei9111.miladypet",
                 version="1.1.0", info_plist={"LSUIElement": True, "NSHighResolutionCapable": True})
else:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="MiladyPet", console=False)
