$ErrorActionPreference = 'Stop'
 $root = Join-Path $env:RUNNER_TEMP 'srac-capella-windows'
$results = Join-Path $root 'results'
$workspace = Join-Path $root 'gui-workspace'
$sample = Join-Path $root 'sample'
$capella = Get-ChildItem -LiteralPath (Join-Path $root 'product') -Recurse -File -Filter capella.exe | Select-Object -First 1

Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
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
    [DllImport("user32.dll")] public static extern uint GetMenuItemID(IntPtr menu, int index);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr window, uint message, IntPtr command, IntPtr parameter);
    [DllImport("user32.dll")] public static extern IntPtr GetTopWindow(IntPtr parent);
    [DllImport("user32.dll")] public static extern IntPtr GetWindow(IntPtr window, uint command);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr window, StringBuilder text, int max);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetClassName(IntPtr window, StringBuilder text, int max);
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

function Get-CapellaWindows($processId) {
    $next = [NativeMenu]::GetTopWindow([IntPtr]::Zero)
    for ($i = 0; $next -ne [IntPtr]::Zero -and $i -lt 500; $i++) {
        $owner = [uint32]0
        [void][NativeMenu]::GetWindowThreadProcessId($next, [ref]$owner)
        if ($owner -eq $processId -and [NativeMenu]::IsWindowVisible($next)) {
            $title = New-Object System.Text.StringBuilder 512
            $class = New-Object System.Text.StringBuilder 128
            [void][NativeMenu]::GetWindowText($next, $title, $title.Capacity)
            [void][NativeMenu]::GetClassName($next, $class, $class.Capacity)
            [pscustomobject]@{ Title = $title.ToString(); Class = $class.ToString(); Handle = $next }
        }
        $next = [NativeMenu]::GetWindow($next, 2)
    }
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
    $commandId = [NativeMenu]::GetMenuItemID($submenu, $exportIndex)
    Click-NativeMenuItem ([IntPtr]::Zero) $submenu $exportIndex
    $marker = Join-Path $results 'menu-command.txt'
    Start-Sleep -Seconds 2
    if (!(Test-Path -LiteralPath $marker) -and !(Test-Path -LiteralPath $failure)) {
        if ($commandId -eq [uint32]::MaxValue -or
            ![NativeMenu]::PostMessage($window, 0x111, [IntPtr]$commandId, [IntPtr]::Zero)) {
            throw 'Windows refused to dispatch the native export menu command'
        }
    }
    Write-Output "Activated the native Capella export menu for $($selection[1]) in $($selection[2])"

    $deadline = [DateTime]::UtcNow.AddMinutes(1)
    $dialog = $null
    $seen = @()
    do {
        if (Test-Path -LiteralPath $failure) {
            throw (Get-Content -LiteralPath $failure -Raw)
        }
        $seen = @(Get-CapellaWindows $workbenchProcessId)
        $dialog = $seen | Where-Object {
            $_.Title -eq 'Export SRAC Capella evidence' -or ($_.Title -eq 'Save As' -and $_.Class -eq '#32770')
        } | Select-Object -First 1
        if (!$dialog) { Start-Sleep -Milliseconds 500 }
    } until ($dialog -or $capellaProcess.HasExited -or [DateTime]::UtcNow -ge $deadline)
    if (Test-Path -LiteralPath $marker) { Get-Content -LiteralPath $marker }
    if (!$dialog) {
        $seen | Format-List
        throw "Capella did not present the native SRAC Save dialog. Launcher exit status: $($capellaProcess.HasExited)"
    }
    $dialog = [System.Windows.Automation.AutomationElement]::FromHandle($dialog.Handle)
    $nameCondition = [System.Windows.Automation.PropertyCondition]::new($automationId, '1001')
    $saveCondition = [System.Windows.Automation.PropertyCondition]::new($automationId, '1')
    $filename = $dialog.FindAll($descendants, $nameCondition) | Where-Object {
        $_.Current.Name -like 'srac-capella-evidence*' -and !$_.Current.IsOffscreen
    } | Select-Object -First 1
    $saveButton = $dialog.FindFirst($descendants, $saveCondition)
    if (!$filename -or !$saveButton) { throw 'Could not locate the prefilled file name and Save controls' }

    [void][NativeMenu]::SetForegroundWindow([IntPtr]$dialog.Current.NativeWindowHandle)
    $bounds = $filename.Current.BoundingRectangle
    if ($bounds.IsEmpty -or $bounds.Width -le 0) { throw 'Native file name input is not visible' }
    [void][NativeMenu]::SetCursorPos([int]($bounds.Left + $bounds.Width / 2), [int]($bounds.Top + $bounds.Height / 2))
    [NativeMenu]::mouse_event(2, 0, 0, 0, [UIntPtr]::Zero)
    [NativeMenu]::mouse_event(4, 0, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds 250
    [System.Windows.Forms.Clipboard]::SetText($evidence)
    [System.Windows.Forms.SendKeys]::SendWait('^a')
    [System.Windows.Forms.SendKeys]::SendWait('^v')
    Start-Sleep -Milliseconds 400
    Write-Output "Native file name control now reads: $($filename.Current.Name)"
    Write-Output 'Native Save dialog displayed and populated'
    # Press the dialog's default Save action while the filename field has focus.
    [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
    Start-Sleep -Seconds 2
    $stillOpen = Get-CapellaWindows $workbenchProcessId | Where-Object {
        $_.Title -eq 'Export SRAC Capella evidence' -or ($_.Title -eq 'Save As' -and $_.Class -eq '#32770')
    } | Select-Object -First 1
    if ($stillOpen) {
        [void][NativeMenu]::SetForegroundWindow($stillOpen.Handle)
        [System.Windows.Forms.SendKeys]::SendWait('%s')
        Start-Sleep -Seconds 2
        $stillOpen = Get-CapellaWindows $workbenchProcessId | Where-Object { $_.Handle -eq $stillOpen.Handle }
        if ($stillOpen) {
            [void][NativeMenu]::PostMessage($stillOpen.Handle, 0x111, [IntPtr]1, [IntPtr]::Zero)
        }
    }
    $deadline = [DateTime]::UtcNow.AddMinutes(1)
    while ((!(Test-Path -LiteralPath $manifest)) -and [DateTime]::UtcNow -lt $deadline) {
        if (Test-Path -LiteralPath $failure) { throw (Get-Content -LiteralPath $failure -Raw) }
        Start-Sleep -Milliseconds 250
    }
    if (!(Test-Path -LiteralPath $manifest)) {
        if (Test-Path -LiteralPath $marker) { Get-Content -LiteralPath $marker }
        $windows = @(Get-CapellaWindows $workbenchProcessId)
        $windows | Format-List
        foreach ($windowInfo in $windows) {
            if ($windowInfo.Class -eq '#32770' -or $windowInfo.Title -like '*SRAC*') {
                $element = [System.Windows.Automation.AutomationElement]::FromHandle($windowInfo.Handle)
                $element.FindAll($descendants, $all) | ForEach-Object {
                    if ($_.Current.Name) { Write-Output "$($_.Current.AutomationId) $($_.Current.Name)" }
                }
            }
        }
        throw 'The native Save action did not produce the evidence and manifest'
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
        if (!(Test-Path -LiteralPath (Join-Path $results 'gui-test-result.txt'))) {
            Get-Content -LiteralPath $workspaceLog -Tail 60
        }
    }
}
