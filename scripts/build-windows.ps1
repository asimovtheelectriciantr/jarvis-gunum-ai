$ErrorActionPreference='Stop'
Set-Location -LiteralPath (Split-Path $PSScriptRoot)
$env:HF_HUB_OFFLINE='1'
& .\.venv\Scripts\python.exe -m PyInstaller --onefile --name Jarvis --paths . --add-data 'jarvis/web:jarvis/web' --collect-all faster_whisper --collect-data _sounddevice_data --collect-binaries ctranslate2 --collect-binaries onnxruntime --collect-submodules keyring.backends --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.lifespan.on --exclude-module pytest --exclude-module tkinter --exclude-module IPython --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PySide6 --exclude-module torch --exclude-module tensorflow --exclude-module scipy --exclude-module pandas --exclude-module notebook scripts/windows.py
if($LASTEXITCODE -ne 0){throw 'Paket üretilemedi.'}
& .\dist\Jarvis.exe --verify-offline
if($LASTEXITCODE -ne 0){throw 'Denetim başarısız.'}
