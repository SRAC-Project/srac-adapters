$ErrorActionPreference = 'Stop'
 $root = Join-Path $env:RUNNER_TEMP 'srac-capella-windows'
$results = Join-Path $root 'results'
$workspace = Join-Path $root 'gui-workspace'
$sample = Join-Path $root 'sample'
$capella = Get-ChildItem -LiteralPath (Join-Path $root 'product') -Recurse -File -Filter capella.exe | Select-Object -First 1

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$automationRoot = [System.Windows.Automation.AutomationElement]::RootElement
$children = [System.Windows.Automation.TreeScope]::Children
$descendants = [System.Windows.Automation.TreeScope]::Descendants
$automationId = [System.Windows.Automation.AutomationElement]::AutomationIdProperty
$all = [System.Windows.Automation.Condition]::TrueCondition
$failure = Join-Path $results 'gui-failure.txt'
$progress = Join-Path $results 'gui-progress.txt'
$selected = Join-Path $results 'selected-element.txt'
$evidence = Join-Path $results 'windows-menu-export.json'
$manifest = "$evidence.manifest.json"

Add-Type @'
using System;
using System.Runtime.InteropServices;
using System.Text;
public static class NativeMenu {
    [StructLayout(LayoutKind.Sequential)]
    public struct Rect { public int Left, Top, Right, Bottom; }
    [DllImport("user32.dll")] public static extern IntPtr GetMenu(IntPtr window);
    [DllImport("user32.dll")] public static extern IntPtr GetSubMenu(IntPtr menu, int index);
    [DllImport("user32.dll")] public static extern int GetMenuItemCount(IntPtr menu);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetMenuString(IntPtr menu, uint index, StringBuilder text, int max, uint flags);
    [DllImport("user32.dll")]
    public static extern bool GetMenuItemRect(IntPtr window, IntPtr menu, uint index, out Rect rectangle);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr window);
    [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
    [DllImport("user32.dll")] public static extern void mouse_event(uint flags, uint x, uint y, uint data, UIntPtr extra);
}
'@

function Find-NativeMenuItem($menu, $label) {
    $captions = @()
    for ($i = 0; $i -lt [NativeMenu]::GetMenuItemCount($menu); $i++) {
        $caption = New-Object System.Text.StringBuilder 256
        [void][NativeMenu]::GetMenuString($menu, $i, $caption, $caption.Capacity, 0x400)
        $clean = $caption.ToString().Replace('&', '')
        $captions += $clean
        if ($clean.StartsWith($label, [StringComparison]::OrdinalIgnoreCase)) { return $i }
    }
    throw "Could not find native menu item '$label'. Available: $($captions -join ' | ')"
}

function Click-NativeMenuItem($window, $menu, $index) {
    $bounds = New-Object NativeMenu+Rect
    if (![NativeMenu]::GetMenuItemRect($window, $menu, $index, [ref]$bounds) -or
        $bounds.Right -le $bounds.Left -or $bounds.Bottom -le $bounds.Top) {
        throw "Native menu item $index has no clickable screen rectangle"
    }
    $x = [int](($bounds.Left + $bounds.Right) / 2)
    $y = [int](($bounds.Top + $bounds.Bottom) / 2)
    if (![NativeMenu]::SetCursorPos($x, $y)) { throw 'Could not move the Windows pointer' }
    [NativeMenu]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [NativeMenu]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
}

$arguments = '-clean -nosplash -consoleLog -data "{0}" -vm "{1}" -vmargs "-Dsrac.gui.sample={2}" "-Dsrac.gui.results={3}"' -f $workspace, (Join-Path $env:JAVA_HOME 'bin/javaw.exe'), $sample, $results
$capellaProcess = Start-Process -FilePath $capella.FullName -ArgumentList $arguments -PassThru
try {
    $startupDeadline = [DateTime]::UtcNow.AddMinutes(2)
    do {
        if (Test-Path -LiteralPath $failure) { throw (Get-Content -LiteralPath $failure -Raw) }
        $selection = if (Test-Path -LiteralPath $selected) { @(Get-Content -LiteralPath $selected) } else { @() }
        if ($selection.Count -lt 4) { Start-Sleep -Milliseconds 500 }
    } until ($selection.Count -ge 4 -or [DateTime]::UtcNow -ge $startupDeadline)
    if ($selection.Count -lt 4) {
        if (Test-Path -LiteralPath $progress) { Get-Content -LiteralPath $progress }
        throw 'The Capella workbench did not publish a live diagram selection'
    }

    $workbenchProcessId = [int]$selection[3]
    $window = (Get-Process -Id $workbenchProcessId).MainWindowHandle
    if ($window -eq [IntPtr]::Zero) { throw "No Capella workbench window for process $workbenchProcessId" }
    [void][NativeMenu]::SetForegroundWindow($window)
    $menu = [NativeMenu]::GetMenu($window)
    $menuIndex = Find-NativeMenuItem $menu 'SRAC'
    Click-NativeMenuItem $window $menu $menuIndex
    Start-Sleep -Milliseconds 750
    $submenu = [NativeMenu]::GetSubMenu($menu, $menuIndex)
    $exportIndex = Find-NativeMenuItem $submenu 'Export SRAC evidence from Capella'
    Click-NativeMenuItem ([IntPtr]::Zero) $submenu $exportIndex
    Write-Output "Clicked the native Capella export menu for $($selection[1]) in $($selection[2])"

    $deadline = [DateTime]::UtcNow.AddMinutes(1)
    $dialog = $null
    $seen = @()
    do {
        if (Test-Path -LiteralPath $failure) {
            throw (Get-Content -LiteralPath $failure -Raw)
        }
        $seen = @($automationRoot.FindAll($children, $all) | ForEach-Object {
            [pscustomobject]@{ Element = $_; Title = $_.Current.Name; ProcessId = $_.Current.ProcessId }
        })
        if (Test-Path -LiteralPath $selected) {
            $actualProcessId = (Get-Content -LiteralPath $selected)[3]
            $dialog = $seen | Where-Object {
                $_.Title -eq 'Export SRAC Capella evidence' -and $_.ProcessId -eq $actualProcessId
            } | Select-Object -First 1
        }
        if (!$dialog) { Start-Sleep -Milliseconds 500 }
    } until ($dialog -or $capellaProcess.HasExited -or [DateTime]::UtcNow -ge $deadline)
    if (!$dialog) {
        if (Test-Path -LiteralPath $progress) { Get-Content -LiteralPath $progress }
        if (Test-Path -LiteralPath $selected) { Get-Content -LiteralPath $selected }
        $seen | Select-Object Title, ProcessId | Format-List
        throw "Capella did not present the native SRAC Save dialog. Launcher exit status: $($capellaProcess.HasExited)"
    }
    $dialog = $dialog.Element
    $nameCondition = [System.Windows.Automation.PropertyCondition]::new($automationId, '1001')
    $saveCondition = [System.Windows.Automation.PropertyCondition]::new($automationId, '1')
    $filename = $dialog.FindFirst($descendants, $nameCondition)
    $saveButton = $dialog.FindFirst($descendants, $saveCondition)
    if (!$filename -or !$saveButton) {
        $dialog.FindAll($descendants, $all) | ForEach-Object {
            Write-Output "$($_.Current.AutomationId) $($_.Current.Name) $($_.Current.ControlType.ProgrammaticName)"
        }
        throw 'Could not locate the native file name and Save controls'
    }
    $filename.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).SetValue($evidence)
    Write-Output 'Native Save dialog displayed and populated'
    $saveButton.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern).Invoke()
    $deadline = [DateTime]::UtcNow.AddMinutes(1)
    while ((!(Test-Path -LiteralPath $manifest)) -and [DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath $failure) { throw (Get-Content -LiteralPath $failure -Raw) }
        Start-Sleep -Milliseconds 250
    }
    $expected = Get-Content -LiteralPath $selected
    $data = Get-Content -LiteralPath $evidence -Raw | ConvertFrom-Json
    $metadata = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json
    $file = Get-Item -LiteralPath $evidence
    $digest = (Get-FileHash -LiteralPath $evidence -Algorithm SHA256).Hash
    if ($data.selectedElementUri -cne $expected[0] -or $data.selectedElementType -cne $expected[1] -or
        $metadata.files[0].path -cne $file.Name -or $metadata.files[0].sha256 -ne $digest -or
        $metadata.files[0].sizeBytes -ne $file.Length -or
        !($data.objects | Where-Object { $_.artifactUri -ceq $expected[0] })) {
        throw 'Exported evidence did not match the live diagram selection or the saved manifest'
    }
    "PASS: Exported $($expected[1]) selected in $($expected[2]) through the SRAC menu and native Save dialog" |
        Tee-Object -FilePath (Join-Path $results 'gui-test-result.txt')
} finally {
    if ($workbenchProcessId -and $workbenchProcessId -ne $capellaProcess.Id) {
        Stop-Process -Id $workbenchProcessId -ErrorAction SilentlyContinue
    }
    if (!$capellaProcess.HasExited) { Stop-Process -Id $capellaProcess.Id }
    $workspaceLog = Join-Path $workspace '.metadata/.log'
    if (Test-Path -LiteralPath $workspaceLog) {
        Copy-Item -LiteralPath $workspaceLog -Destination (Join-Path $results 'windows-workbench.log')
    }
}
