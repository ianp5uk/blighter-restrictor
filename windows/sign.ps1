# -----------------------------------------------------------------------------
# Blighter Restrictor - code-sign Windows files with SSL.com eSigner.
#
# Purpose: used by the GitHub build (.github/workflows/windows.yml) only when
# it is run by hand with "sign" ticked - never on ordinary pushes.  Each file
# given is signed in place with CodeSignTool (installed beforehand by
# SSL.com's action, which sets CODE_SIGN_TOOL_PATH), timestamped by SSL.com,
# then checked with signtool verify; any failure stops the build.  The login
# comes from the "signing" environment's secrets as environment variables
# (ES_USERNAME, ES_PASSWORD, ES_CREDENTIAL_ID, ES_TOTP_SECRET).  Each file
# uses one of the month's eSigner signings.
# Usage:  pwsh windows\sign.ps1 <file.exe> [<file.exe> ...]
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------
$ErrorActionPreference = "Stop"
if (-not $args) { throw "usage: sign.ps1 <file> [<file> ...]" }
foreach ($v in "ES_USERNAME", "ES_PASSWORD", "ES_CREDENTIAL_ID", "ES_TOTP_SECRET", "CODE_SIGN_TOOL_PATH") {
    if (-not (Get-Item "env:$v" -ErrorAction SilentlyContinue).Value) { throw "$v is not set" }
}
$java = Join-Path $env:JAVA_HOME "bin\java.exe"
$jar = (Get-ChildItem (Join-Path $env:CODE_SIGN_TOOL_PATH "jar\code_sign_tool-*.jar") | Select-Object -First 1).FullName
$signtool = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" |
             Sort-Object FullName | Select-Object -Last 1).FullName

foreach ($a in $args) {
    $file = (Resolve-Path $a).Path
    $out = Join-Path ([IO.Path]::GetTempPath()) ("signed-" + [guid]::NewGuid())
    New-Item -ItemType Directory $out | Out-Null
    Write-Host "Signing $file"
    Push-Location $env:CODE_SIGN_TOOL_PATH        # CodeSignTool reads conf\ from here
    try {
        $log = & $java -jar $jar sign "-username=$env:ES_USERNAME" "-password=$env:ES_PASSWORD" `
                 "-credential_id=$env:ES_CREDENTIAL_ID" "-totp_secret=$env:ES_TOTP_SECRET" `
                 "-input_file_path=$file" "-output_dir_path=$out" 2>&1
        $code = $LASTEXITCODE
    } finally { Pop-Location }
    $log | ForEach-Object { Write-Host "  $_" }
    $signed = Join-Path $out (Split-Path $file -Leaf)
    if ($code -ne 0 -or ($log -join "`n") -match "Error|error|Missing|invalid" -or -not (Test-Path $signed)) {
        throw "signing failed: $file"
    }
    Move-Item $signed $file -Force
    Remove-Item $out -Recurse -Force
    & $signtool verify /pa $file
    if ($LASTEXITCODE -ne 0) { throw "signtool verify failed: $file" }
    $sig = Get-AuthenticodeSignature $file
    if ($sig.Status -ne "Valid") { throw "signature not valid: $file ($($sig.Status))" }
    Write-Host "OK: $(Split-Path $file -Leaf) signed by $($sig.SignerCertificate.Subject)"
}
