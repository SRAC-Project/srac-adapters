$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true

$adapter = (Get-Item -LiteralPath $PSScriptRoot).Parent.FullName
$root = Join-Path $env:RUNNER_TEMP 'srac-capella-windows'
$productRoot = Join-Path $root 'product'
$sampleRoot = Join-Path $root 'sample'
$results = Join-Path $root 'results'
New-Item -ItemType Directory -Path $productRoot, $sampleRoot, $results | Out-Null

$mirror = 'https://ftp2.osuosl.org/pub/eclipse/capella'
$productZip = Join-Path $root 'capella.zip'
$sampleZip = Join-Path $root 'sample.zip'
curl.exe --fail --location --retry 3 "$mirror/core/products/releases/7.0.1/capella-7.0.1.202503211540-win32-win32-x86_64.zip" --output $productZip
curl.exe --fail --location --retry 3 "$mirror/samples/7.0.0/InFlightEntertainmentSystem.zip" --output $sampleZip
Get-FileHash -LiteralPath $productZip, $sampleZip -Algorithm SHA256 |
    Format-List | Out-File -LiteralPath (Join-Path $results 'downloads.sha256')
tar.exe -xf $productZip -C $productRoot
tar.exe -xf $sampleZip -C $sampleRoot

$executable = Get-ChildItem -LiteralPath $productRoot -Recurse -File -Filter capella.exe | Select-Object -First 1
if (!$executable) {
    throw 'Capella launcher is missing from the Windows distribution'
}
$model = Get-ChildItem -LiteralPath $sampleRoot -Recurse -File -Include *.capella, *.melodymodeller | Select-Object -First 1
if (!$model) {
    throw 'No semantic model found in the sample'
}
$product = $executable.Directory.FullName
$launcher = Get-ChildItem -LiteralPath (Join-Path $product 'plugins') -File -Filter 'org.eclipse.equinox.launcher_*.jar' |
    Select-Object -First 1
if (!$launcher) {
    throw 'Equinox launcher JAR is missing from the Windows distribution'
}
$java = Join-Path $env:JAVA_HOME 'bin/java.exe'
$configuration = Join-Path $product 'configuration'
$repository = [uri]::new((Join-Path $adapter 'repository/target/repository')).AbsoluteUri
$workspace = Join-Path $root 'workspace'
$launcherArgs = @('-jar', $launcher.FullName, '-install', $product, '-configuration', $configuration,
    '-data', $workspace, '-nosplash', '-consoleLog')

$installArgs = @('-application', 'org.eclipse.equinox.p2.director', '-repository', $repository,
    '-installIU', 'org.srac.adapter.capella.feature.feature.group')
& $java @launcherArgs @installArgs
& $java @launcherArgs -application org.eclipse.equinox.p2.director -listInstalledRoots |
    Set-Content -LiteralPath (Join-Path $results 'installed-roots.txt')
if (!(Select-String -LiteralPath (Join-Path $results 'installed-roots.txt') -SimpleMatch 'org.srac.adapter.capella.feature.feature.group')) {
    throw 'The SRAC Capella feature is not installed'
}
$dropins = Join-Path $product 'dropins'
New-Item -ItemType Directory -Path $dropins -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $adapter 'smoke/target') -File -Filter 'org.srac.adapter.capella.smoke-*.jar' |
    Copy-Item -Destination $dropins
if ($env:SRAC_GUI_ONLY -eq 'true') { return }

$verifyArgs = @('-clean', '-application', 'org.srac.adapter.capella.smoke.verify')
& $java "-Dsrac.sample=$($model.FullName)" "-Dsrac.results=$results" @launcherArgs @verifyArgs

$evidence = Get-Item -LiteralPath (Join-Path $results 'manifest.json')
$export = Get-Content -LiteralPath $evidence.FullName -Raw | ConvertFrom-Json
$manifest = Get-Content -LiteralPath ($evidence.FullName + '.manifest.json') -Raw | ConvertFrom-Json
$hash = (Get-FileHash -LiteralPath $evidence.FullName -Algorithm SHA256).Hash
if ($export.coverage.safetyDeterminationPerformed -ne $false -or $export.objects.Count -le 100 -or
        $manifest.files[0].sha256 -ne $hash -or $manifest.files[0].sizeBytes -ne $evidence.Length) {
    throw 'Evidence JSON or manifest validation failed'
}
Write-Output 'PASS: Windows Capella runtime export and manifest validation'
