# -----------------------------------------------------------------------------
# Blighter Restrictor - run Microsoft's Windows App Certification Kit (WACK)
# on the MSIX (since 1.4.7).
#
# Purpose: the Store runs similar checks during certification, so this finds
# problems before Microsoft's testers do.  WACK has to install the package
# to test it, and Windows only installs a signed one, so this signs a COPY
# (dist\wack\BlighterRestrictor-<ver>-wacktest.msix) with a throwaway
# self-signed certificate made here, whose subject is the package's
# Publisher.  The certificate is trusted only for the test and deleted
# afterwards.  It is not the eSigner certificate (no signings are used), and
# the real dist\BlighterRestrictor-<ver>.msix is left unsigned for the Store.
# Writes dist\wack\wack-report.xml and prints the overall result and every
# test that did not pass.  Exit code 0 = PASS, 2 = WACK reported FAIL,
# 1 = could not run.
# Usage (after build_msix.ps1, as administrator):  pwsh windows\wack_msix.ps1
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
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

$msix = Get-ChildItem dist\BlighterRestrictor-*.msix | Select-Object -First 1
if (-not $msix) { Write-Host "No MSIX in dist - run build_msix.ps1 first"; exit 1 }
$appcert = Join-Path ${env:ProgramFiles(x86)} "Windows Kits\10\App Certification Kit\appcert.exe"
if (-not (Test-Path $appcert)) { Write-Host "appcert.exe (Windows App Certification Kit) not found at $appcert"; exit 1 }
$signtool = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe" | Sort-Object FullName | Select-Object -Last 1
if (-not $signtool) { Write-Host "signtool.exe not found"; exit 1 }

$out = "dist\wack"
New-Item -ItemType Directory -Path $out -Force | Out-Null
$test = Join-Path $out ($msix.BaseName + "-wacktest.msix")
Copy-Item $msix.FullName $test -Force
[xml]$man = Get-Content dist\msix-layout\AppxManifest.xml
$publisher = $man.Package.Identity.Publisher
Write-Host "Package publisher: $publisher"

# Throwaway code-signing certificate with the package's Publisher as subject.
$cert = New-SelfSignedCertificate -Type Custom -Subject $publisher -KeyUsage DigitalSignature `
    -FriendlyName "Blighter WACK test (throwaway)" -CertStoreLocation Cert:\CurrentUser\My `
    -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}") -NotAfter (Get-Date).AddDays(1)
$cer = Join-Path $env:TEMP "blighter-wack.cer"
Export-Certificate -Cert $cert -FilePath $cer | Out-Null
Import-Certificate -FilePath $cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
$code = 1
try {
    & $signtool.FullName sign /fd SHA256 /sha1 $cert.Thumbprint $test
    if ($LASTEXITCODE) { throw "signtool failed" }

    $report = Join-Path (Resolve-Path $out) "wack-report.xml"
    & $appcert reset | Out-Null
    Write-Host "Running WACK (several minutes)..."
    & $appcert test -appxpackagepath (Resolve-Path $test).Path -reportoutputpath $report
    if (-not (Test-Path $report)) { throw "WACK wrote no report (exit code $LASTEXITCODE)" }

    [xml]$r = Get-Content $report
    $overall = $r.REPORT.OVERALL_RESULT
    Write-Host ""
    Write-Host "WACK overall result: $overall"
    foreach ($t in $r.SelectNodes("//TEST")) {
        $res = $t.RESULT.InnerText
        if (-not $res) { $res = $t.RESULT }
        if ("$res" -notmatch "PASS") {
            Write-Host ("  {0}: {1}" -f $t.NAME, $res)
            foreach ($m in $t.SelectNodes(".//MESSAGE")) {
                $txt = $m.TEXT; if (-not $txt) { $txt = $m.InnerText }
                if ($txt) { Write-Host "      $txt" }
            }
        }
    }
    $code = if ("$overall" -match "PASS") { 0 } else { 2 }
} catch {
    Write-Host "WACK could not run: $($_.Exception.Message)"
    $code = 1
} finally {
    Get-ChildItem Cert:\LocalMachine\TrustedPeople | Where-Object Thumbprint -eq $cert.Thumbprint | Remove-Item -ErrorAction SilentlyContinue
    Remove-Item "Cert:\CurrentUser\My\$($cert.Thumbprint)" -ErrorAction SilentlyContinue
    Remove-Item $cer -ErrorAction SilentlyContinue
}
exit $code
