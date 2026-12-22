# Dot-source from PowerShell on the team machine. No persistent environment edits.
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$run = 'D:\VNPT-AI-QTECH-runtime'
$py = Join-Path $run 'venv\Scripts\python.exe'
$kit = Join-Path $root 'data-and-API-instructions\vnptai-track2-kit-public-100\kit'
if (-not (Test-Path -LiteralPath $py -PathType Leaf)) { throw 'Missing Python runtime on D' }
if (-not (Test-Path -LiteralPath (Join-Path $kit 'track2.json'))) { throw 'Missing Track 2 kit' }
$env:PYTHONPATH = $root
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
$env:LITELLM_LOCAL_MODEL_COST_MAP = 'True'
$env:HARBOR_TELEMETRY = '0'
$env:TMP = Join-Path $run 'tmp'
$env:TEMP = $env:TMP
$env:UV_CACHE_DIR = Join-Path $run 'uv-cache'
$env:RUFF_CACHE_DIR = Join-Path $run 'ruff-cache'
$env:PIP_CACHE_DIR = Join-Path $run 'pip-cache'
$env:PATH = "$(Split-Path -Parent $py);$env:PATH"
