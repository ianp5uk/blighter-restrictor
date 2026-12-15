# -----------------------------------------------------------------------------
# Blighter Restrictor - pack the parent app as an MSIX (since 1.4.7).
#
# Purpose: after build_windows.ps1, wrap dist\BlighterRestrictor (the
# PyInstaller app folder) into dist\BlighterRestrictor-<ver>.msix for the
# Microsoft Store, alongside the usual Setup exe.  It copies the app folder
# into a package layout (dist\msix-layout), adds windows\msix\Assets and the
# manifest with its @...@ values filled in, and packs it with makeappx from
# the Windows SDK (after makepri builds resources.pri, the icon index).
# The package is not signed here: the Store signs it after
# certification.  The layout folder can be tried out without a signature
# (Developer Mode, then Add-AppxPackage -Register dist\msix-layout\AppxManifest.xml).
# Identity: -IdentityName / -Publisher / -PublisherDisplay must be the
# values from Partner Center (Product identity) for a Store upload; the
# defaults are those values (reserved 15 Dec 2026, publisher Sumtrol).
# Usage:  pwsh windows\build_msix.ps1 [-IdentityName ...] [-Publisher ...] [-PublisherDisplay ...]
#
# Copyright (C) 2026 Ian Packer
# SPDX-License-Identifier: GPL-3.0-or-later
# This program is free software: you can redistribute it and/or modify it
# under the terms of the GNU General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version.  It is distributed WITHOUT ANY WARRANTY; see the
# LICENSE file or <https://www.gnu.org/licenses/> for details.
# -----------------------------------------------------------------------------
param(
    [string]$IdentityName = "Sumtrol.BlighterRestrictor",
    [string]$Publisher = "CN=5D538A71-9585-44C2-A088-4261CBA73EEB",
    [string]$PublisherDisplay = "Sumtrol"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $root

$ver = (Select-String -Path parent\blighter_parent\__init__.py -Pattern '__version__ = "(.+)"').Matches[0].Groups[1].Value
$parts = @($ver.Split(".") | ForEach-Object { [int]$_ })
while ($parts.Count -lt 3) { $parts += 0 }
$msixVer = "{0}.{1}.{2}.0" -f $parts[0], $parts[1], $parts[2]     # the Store needs the 4th part 0

$app = "dist\BlighterRestrictor"
if (-not (Test-Path "$app\BlighterRestrictor.exe")) { throw "Build the app first (windows\build_windows.ps1)" }
$layout = "dist\msix-layout"
if (Test-Path $layout) { Remove-Item $layout -Recurse -Force }
Copy-Item $app $layout -Recurse
Copy-Item windows\msix\Assets "$layout\Assets" -Recurse

$esc = { param($s) [Security.SecurityElement]::Escape($s) }
$manifest = Get-Content windows\msix\AppxManifest.xml -Raw
$manifest = $manifest.Replace("@IDENTITY_NAME@", (& $esc $IdentityName))
$manifest = $manifest.Replace("@PUBLISHER@", (& $esc $Publisher))
$manifest = $manifest.Replace("@PUBLISHER_DISPLAY@", (& $esc $PublisherDisplay))
$manifest = $manifest.Replace("@VERSION@", $msixVer)
Set-Content "$layout\AppxManifest.xml" $manifest -Encoding UTF8

$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" -ErrorAction SilentlyContinue |
            Sort-Object FullName | Select-Object -Last 1
if (-not $makeappx) { throw "makeappx.exe not found - install the Windows 10/11 SDK" }

# resources.pri: the index Windows uses to pick the right icon size (and the
# unplated taskbar icons) from Assets.  Without it only the plain file
# names are used and the taskbar shows the icon on a coloured square.
$makepri = Join-Path (Split-Path $makeappx.FullName) "makepri.exe"
$priConf = Join-Path $env:TEMP "blighter-priconfig.xml"
& $makepri createconfig /cf $priConf /dq en-GB /pv 10.0.0 /o | Out-Null
if ($LASTEXITCODE) { throw "makepri createconfig failed" }
& $makepri new /pr $layout /cf $priConf /mn "$layout\AppxManifest.xml" /of "$layout\resources.pri" /o | Out-Null
if ($LASTEXITCODE) { throw "makepri new failed" }
$out = "dist\BlighterRestrictor-$ver.msix"
& $makeappx.FullName pack /d $layout /p $out /o
if ($LASTEXITCODE) { throw "makeappx failed" }
Write-Host "MSIX: $out (version $msixVer, identity $IdentityName)"
