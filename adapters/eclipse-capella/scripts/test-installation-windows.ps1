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
$repository = $env:SRAC_HOSTED_REPOSITORY
$expectedVersion = $env:SRAC_EXPECTED_CAPELLA_VERSION
$expectedHash = $env:SRAC_EXPECTED_CAPELLA_BUNDLE_SHA256
if (![uri]::IsWellFormedUriString($repository, [UriKind]::Absolute) -or ([uri]$repository).Scheme -ne 'https' -or
    $expectedVersion -notmatch '^0\.1\.0\.\d{12}$' -or $expectedHash -notmatch '^[0-9a-f]{64}$') {
    throw 'This verification requires a public HTTPS repository and the exact expected bundle version and hash'
}
Write-Output "Installing Capella exporter $expectedVersion from $repository"
$workspace = Join-Path $root 'workspace'
$launcherArgs = @('-jar', $launcher.FullName, '-install', $product, '-configuration', $configuration,
    '-data', $workspace, '-nosplash', '-consoleLog')

$installArgs = @('-application', 'org.eclipse.equinox.p2.director', '-repository', $repository,
    '-installIU', "org.srac.adapter.capella.feature.feature.group/$expectedVersion")
& $java @launcherArgs @installArgs
& $java @launcherArgs -application org.eclipse.equinox.p2.director -listInstalledRoots |
    Set-Content -LiteralPath (Join-Path $results 'installed-roots.txt')
if (!(Select-String -LiteralPath (Join-Path $results 'installed-roots.txt') -SimpleMatch 'org.srac.adapter.capella.feature.feature.group')) {
    throw 'The SRAC Capella feature is not installed'
}
$installed = Join-Path $product "plugins/org.srac.adapter.capella_$expectedVersion.jar"
if (!(Test-Path -LiteralPath $installed -PathType Leaf)) {
    throw "The expected Capella exporter bundle was not installed: $expectedVersion"
}
$installedHash = (Get-FileHash -LiteralPath $installed -Algorithm SHA256).Hash
if ($installedHash -ne $expectedHash) {
    throw "Installed exporter hash does not match the merged build: $installedHash"
}
"$expectedVersion $installedHash $repository" | Tee-Object -FilePath (Join-Path $results 'verified-hosted-bundle.txt')
$dropins = Join-Path $product 'dropins'
New-Item -ItemType Directory -Path $dropins -Force | Out-Null
Get-ChildItem -LiteralPath (Join-Path $adapter 'smoke/target') -File -Filter 'org.srac.adapter.capella.smoke-*.jar' |
    Copy-Item -Destination $dropins
# The next step verifies export through the full Windows workbench.
