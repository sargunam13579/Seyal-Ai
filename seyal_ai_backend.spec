# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec file for Seyal AI backend bundling
# Builds a single-file Windows exe: seyal_ai_backend.exe

import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

# Collect all data/binaries from google-genai and uvicorn
datas = [
    # Bundle the Seyal AI config TOML
    ('config/default.toml', 'config'),
    # Bundle all seyal_ai source code as a package
    ('src/seyal_ai', 'seyal_ai'),
    # Bundle all 5 local ONNX models (~12.4 MB total)
    ('models', 'models'),
]

binaries = []
hiddenimports = [
    'uvicorn',
    'uvicorn.logging',
    'uvicorn.loops',
    'uvicorn.loops.auto',
    'uvicorn.protocols',
    'uvicorn.protocols.http',
    'uvicorn.protocols.http.auto',
    'uvicorn.protocols.websockets',
    'uvicorn.protocols.websockets.auto',
    'uvicorn.lifespan',
    'uvicorn.lifespan.off',
    'fastapi',
    'starlette',
    'starlette.routing',
    'sqlalchemy',
    'sqlalchemy.dialects.sqlite',
    'aiosqlite',
    'aiofiles',
    'google.genai',
    'google.generativeai',
    'pydantic',
    'pydantic_settings',
    'dotenv',
    'PIL',
    'PIL.Image',
    'seyal_ai.main',
    'seyal_ai.api.app',
    'seyal_ai.api.routes',
    'seyal_ai.core.config',
    'seyal_ai.database.engine',
]

# Collect all submodules from seyal_ai packages
for pkg in ['seyal_ai', 'uvicorn', 'fastapi', 'starlette']:
    hiddenimports += collect_submodules(pkg)

# Collect google-genai and onnxruntime data/binaries
for _pkg in ('google.genai', 'onnxruntime'):
    _datas, _binaries, _imports = collect_all(_pkg)
    datas += _datas
    binaries += _binaries
    hiddenimports += _imports

# Key dependencies hidden imports
hiddenimports += [
    'numpy',
    'onnxruntime',
    'seyal_ai.models',
    'sounddevice',
    'speech_recognition',
    'edge_tts',
    'pyttsx3',
    'psutil',
    'pyautogui',
    'mouseinfo',
    'pygetwindow',
    'pyrect',
    'pyscreeze',
    'pyperclip',
]

a = Analysis(
    ['src/seyal_ai/main.py'],
    pathex=['src'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    excludes=['torch', 'torchvision', 'torchaudio', 'cv2', 'ultralytics', 'tkinter', 'matplotlib', 'pandas', 'scipy', 'chromadb', 'grpcio', 'grpc'],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='seyal_ai_backend',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,       # No console window shown to end user
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='build/icon.png',
)
