# Silkey onedir build 用の設定ファイル (PyInstaller 6.x)
#
# 使い方 (Windows):
#   1. この .spec と Silkey.py と Silkey.ico を同じフォルダに置く
#   2. そのフォルダで PowerShell / コマンドプロンプトを開く (WSL ではない)
#   3. pyinstaller Silkey.spec
#   4. 出来上がりは dist\Silkey\Silkey.exe
#      配布するときは dist\Silkey フォルダごと渡すこと
#      (exe だけコピーしても、隣の _internal が無いと動かない)
#
# .py のファイル名が違う場合は、下の Analysis の 1行目だけ書き換える。
# datas の ('Silkey.ico', '.') は、ウィンドウアイコンとして読むためのもの
# (resource_path() が exe と同じフォルダから読む)。
# EXE の icon='Silkey.ico' は exe ファイル自体のアイコン。

# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['Silkey.py'],
    pathex=[],
    binaries=[],
    datas=[('Silkey.ico', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Silkey',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='Silkey.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='Silkey',
)
