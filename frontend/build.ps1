$ErrorActionPreference = 'Stop'
$source = $PSScriptRoot
$destination = Join-Path $source 'dist'
npm --prefix $source run build:css
if ($LASTEXITCODE -ne 0) { throw 'Dashboard stylesheet build failed.' }

New-Item -ItemType Directory -Force -Path $destination | Out-Null
Copy-Item -LiteralPath (Join-Path $source 'index.html'), (Join-Path $source 'ui.css'), (Join-Path $source 'chart-colors.css'), (Join-Path $source 'script.js'), (Join-Path $source 'demo-data.mjs') -Destination $destination -Force
$fontDestination = Join-Path $destination 'fonts'
New-Item -ItemType Directory -Force -Path $fontDestination | Out-Null
Copy-Item -LiteralPath (Join-Path $source 'fonts/InterVariable.woff2'), (Join-Path $source 'fonts/Inter-LICENSE.txt') -Destination $fontDestination -Force
Write-Output "Frontend copied to $destination"
