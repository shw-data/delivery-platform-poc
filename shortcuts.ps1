# Windows PowerShell:  . .\shortcuts.ps1     then use  kb <command>  and  dp <command>
# Python used: $env:POC_PYTHON, else the .venv inside the knowledge-layer folder.
$global:PocDp = $PSScriptRoot
$global:PocKl = if ($env:KNOWLEDGE_LAYER) { $env:KNOWLEDGE_LAYER } else { Join-Path $PSScriptRoot "..\knowledge-layer" }
$global:PocPy = if ($env:POC_PYTHON) { $env:POC_PYTHON } else { Join-Path $global:PocKl ".venv\Scripts\python.exe" }
function global:kb { & $global:PocPy (Join-Path $global:PocKl "run.py") @args }
function global:dp { & $global:PocPy (Join-Path $global:PocDp "run.py") @args }
