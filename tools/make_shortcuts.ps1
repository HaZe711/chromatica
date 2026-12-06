# Creates desktop shortcuts for start.bat and start-tv.bat with chromatica.ico.
# Run via make-shortcuts.bat in the repo root. Safe to re-run: shortcuts are overwritten.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$desktop = [Environment]::GetFolderPath('Desktop')
$icon = Join-Path $root 'chromatica.ico'
$shell = New-Object -ComObject WScript.Shell

$items = @(
    @{ Name = 'Chromatica';    Bat = 'start.bat';    Desc = 'Chromatica: music visualization on this PC' },
    @{ Name = 'Chromatica TV'; Bat = 'start-tv.bat'; Desc = 'Chromatica with Wi-Fi access for TV and phone remote' }
)

foreach ($item in $items) {
    $path = Join-Path $desktop ($item.Name + '.lnk')
    $lnk = $shell.CreateShortcut($path)
    $lnk.TargetPath = Join-Path $root $item.Bat
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$icon,0"
    $lnk.Description = $item.Desc
    $lnk.Save()
    Write-Host "Created: $path"
}
