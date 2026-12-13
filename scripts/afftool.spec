# AFFtool — PyInstaller spec (Gate B/C: real Windows executable)
# Build: py -m PyInstaller scripts/afftool.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_data_files

block_cipher = None
root = os.path.dirname(os.path.dirname(os.path.abspath(SPEC)))

a = Analysis(
    [os.path.join(root, "scripts", "desktop_app.py")],
    pathex=[root],
    binaries=[],
    datas=[
        (os.path.join(root, "public"), "public"),
        (os.path.join(root, "extension"), "extension"),
    ],
    hiddenimports=["waitress", "webview.platforms.edgechromium", "clr_loader"],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "torch", "IPython"],
    win_private_assemblies=False, win_no_prefer_redirects=False,
    cipher=block_cipher, noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="AFFtool",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # no CMD window: native WebView2 is the only UI
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,             # no proprietary icon asset; add before commercial signing
)
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False,
               name="AFFtool")
