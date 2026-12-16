# Builds the Windows installer:
#   powershell -ExecutionPolicy Bypass -File .\build.ps1
# Needs uv and Inno Setup 6. The result is dist\KurakaniSetup-<version>.exe.

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Invoke-Step([string] $Name, [scriptblock] $Command) {
    Write-Host "`n=== $Name" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Command
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $Name" -ForegroundColor Red
        exit 1
    }
}

$innoFolders = "$env:LOCALAPPDATA\Programs", ${env:ProgramFiles(x86)}, $env:ProgramFiles
$iscc = $innoFolders | ForEach-Object { "$_\Inno Setup 6\ISCC.exe" } |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup 6 is missing. Install it with: winget install --id JRSoftware.InnoSetup -e --scope user"
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv is missing. Install it with: winget install --id astral-sh.uv -e"
}

$python = "$PSScriptRoot\.venv-build\Scripts\python.exe"
$app = "$PSScriptRoot\dist\Kurakani"
$env:PYTHONDONTWRITEBYTECODE = "1"

Invoke-Step "Prepare the build environment" {
    uv venv --quiet --clear --python 3.11 .venv-build
    if ($LASTEXITCODE -eq 0) {
        uv pip install --quiet --no-deps --python $python -r requirements-build.txt
    }
}
$version = & $python -c "import kurakani; print(kurakani.__version__)"
Write-Host "Version $version"

Invoke-Step "Run the tests" {
    $env:PYTHONPATH = "$PSScriptRoot\installer\stubs"  # in place of PyAV, as in the app
    & $python -W ignore::ResourceWarning -m unittest discover tests
    Remove-Item Env:PYTHONPATH
}

foreach ($folder in "build", "dist") {
    if (Test-Path $folder) { Remove-Item $folder -Recurse -Force }
}
Invoke-Step "Draw the icon" { & $python installer\make_icon.py build\kurakani.ico }
Invoke-Step "Build the app" {
    & $python -m PyInstaller installer\kurakani.spec --noconfirm --log-level WARN `
        --distpath dist --workpath build\pyinstaller
}
Invoke-Step "Collect the licences" {
    & $python installer\make_licenses.py "$app\THIRD_PARTY_LICENSES.txt"
}
Invoke-Step "Check the DLLs" { & $python installer\check_dlls.py $app }
Invoke-Step "Run the self-test in the built app" {
    $result = "$PSScriptRoot\build\self-test.txt"
    $arguments = "--self-test `"$result`" --data-dir `"$PSScriptRoot\build\self-test-data`""
    $process = Start-Process "$app\Kurakani.exe" $arguments -Wait -PassThru
    if (Test-Path $result) { Get-Content $result -Encoding UTF8 }
    $global:LASTEXITCODE = $process.ExitCode
}
Invoke-Step "Build the installer" {
    & $iscc /Qp "/DAppVersion=$version" installer\kurakani.iss
}

$setup = Get-Item "dist\KurakaniSetup-$version.exe"
$hash = (Get-FileHash $setup.FullName -Algorithm SHA256).Hash.ToLower()
Write-Host "`nDone: $($setup.FullName)" -ForegroundColor Green
Write-Host ("Size:    {0:N1} MB ({1:N0} bytes)" -f ($setup.Length / 1MB), $setup.Length)
Write-Host "SHA-256: $hash"
