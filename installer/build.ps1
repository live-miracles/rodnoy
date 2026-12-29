# Builds the installer into build/. Needs uv and Inno Setup's compiler.
param([string]$InnoCompiler = "iscc")
$ErrorActionPreference = "Stop"

$root = Split-Path $PSScriptRoot
$build = Join-Path $root "build"
New-Item -ItemType Directory -Force $build | Out-Null

$version = [regex]::Match(
    (Get-Content "$root\pyproject.toml" -Raw), '(?m)^version = "(.+?)"').Groups[1].Value

$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& $compiler /nologo /target:winexe /optimize /codepage:65001 `
    "/out:$build\rodnoy.exe" "/win32icon:$root\src\rodnoy\rodnoy.ico" "$PSScriptRoot\launcher.cs"
if ($LASTEXITCODE) { throw "The launcher did not compile" }

Copy-Item (Get-Command uv).Source "$build\uv.exe" -Force
& $InnoCompiler /Qp "/DVersion=$version" "/DBuild=$build" "$PSScriptRoot\rodnoy.iss"
if ($LASTEXITCODE) { throw "The installer did not build" }
Write-Host "Built $build\rodnoy-setup-$version.exe"
