# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import sys
from PyInstaller.utils.hooks import copy_metadata

root = Path(SPECPATH)
third_party = []
for distribution in (
    "paramiko", "cryptography", "bcrypt", "PyNaCl", "cffi", "invoke",
    "PySide6-Essentials", "shiboken6", "PyInstaller",
):
    third_party.extend(copy_metadata(distribution))

analysis = Analysis(
    [str(root / "pulse_pc.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "pulse.ico"), "."), (str(root / "licenses"), "licenses")] + third_party,
    hiddenimports=[],
    excludes=["tkinter", "unittest"],
    noarchive=False,
)
abi_compat = Path(sys.base_prefix) / "abi3t-compat" / "python3t.dll"
runtime_compat = [(abi_compat.name, str(abi_compat), "BINARY")] if abi_compat.exists() else []

app = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries + runtime_compat,
    analysis.datas,
    [],
    name="Starlight-Status-Windows",
    icon=str(root / "pulse.ico"),
    console=False,
    upx=False,
)


