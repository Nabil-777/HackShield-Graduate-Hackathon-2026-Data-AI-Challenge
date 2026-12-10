param(
    [Parameter(Position=0)]
    [ValidateSet("install", "demo", "test", "verify", "eval", "ui", "api")]
    [string]$Task = "demo"
)

$ErrorActionPreference = "Stop"
$PythonExe = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "python" }

switch ($Task) {
    "install" {
        python -m venv .venv
        .\.venv\Scripts\python.exe -m pip install --upgrade pip
        .\.venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.2" "torchvision>=0.17"
        .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    }
    "demo" {
        & $PythonExe -m vericlaim demo
    }
    "test" {
        & $PythonExe -m pytest -v
    }
    "verify" {
        & $PythonExe scripts\verify_all.py
    }
    "eval" {
        & $PythonExe -m vericlaim eval
    }
    "ui" {
        & $PythonExe -m uvicorn api.main:app --port 8000
    }
    "api" {
        & $PythonExe -m uvicorn api.main:app --reload --port 8000
    }
}
