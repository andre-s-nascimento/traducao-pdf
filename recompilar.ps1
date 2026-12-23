$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$exePath = [System.IO.Path]::GetFullPath(
    (Join-Path $projectRoot "dist\tradutor_rpg_gui.exe")
)

Write-Host "Procurando instâncias do executável deste projeto..."
$processes = Get-CimInstance -ClassName Win32_Process -Filter "Name = 'tradutor_rpg_gui.exe'" |
    Where-Object {
        $_.ExecutablePath -and
        [System.StringComparer]::OrdinalIgnoreCase.Equals(
            [System.IO.Path]::GetFullPath($_.ExecutablePath),
            $exePath
        )
    }

foreach ($process in $processes) {
    $processId = $process.ProcessId
    Write-Host "Encerrando tradutor_rpg_gui.exe (PID $processId)..."
    Stop-Process -Id $processId -Force

    $relogio = [System.Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        $processoAtivo = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $processId"
        $mesmoExecutavelAtivo = $processoAtivo -and $processoAtivo.ExecutablePath -and
            [System.StringComparer]::OrdinalIgnoreCase.Equals(
                [System.IO.Path]::GetFullPath($processoAtivo.ExecutablePath),
                $exePath
            )

        if (-not $mesmoExecutavelAtivo) {
            break
        }
        if ($relogio.Elapsed.TotalSeconds -ge 15) {
            throw "O processo $processId ainda está em execução após 15 segundos."
        }
        Start-Sleep -Milliseconds 250
    }
}

Push-Location $projectRoot
try {
    $specPath = Join-Path $projectRoot "tradutor_rpg_gui.spec"
    $pyInstaller = Get-Command pyinstaller -ErrorAction SilentlyContinue

    if ($pyInstaller) {
        & $pyInstaller.Source --clean --noconfirm $specPath
    }
    else {
        & python -m PyInstaller --clean --noconfirm $specPath
    }

    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller terminou com código de erro $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}

if (-not (Test-Path $exePath)) {
    throw "A compilação terminou, mas o executável não foi encontrado: $exePath"
}

Write-Host "Compilação concluída: $exePath"
