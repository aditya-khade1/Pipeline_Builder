$ErrorActionPreference = "Stop"

foreach ($service in @("frontend", "backend")) {
    $stateFile = Join-Path $PSScriptRoot "flowpilot-$service.pid"
    if (-not (Test-Path $stateFile)) {
        Write-Output "No workspace-managed $service process to stop."
        continue
    }

    $processIdText = (Get-Content -LiteralPath $stateFile -Raw).Trim()
    $processId = 0
    if (-not [int]::TryParse($processIdText, [ref]$processId)) {
        Remove-Item -LiteralPath $stateFile
        throw "Invalid process ID in $stateFile."
    }

    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction SilentlyContinue
    if ($processInfo) {
        $commandLine = [string]$processInfo.CommandLine
        $isExpected = if ($service -eq "backend") {
            $processInfo.Name -match "^python(w)?\.exe$" -and $commandLine -match "(?i)-m\s+uvicorn\s+main:app"
        } else {
            $processInfo.Name -match "^node\.exe$" -and $commandLine -match "(?i)react-scripts[\\/]+scripts[\\/]+start\.js"
        }

        if ($isExpected) {
            Stop-Process -Id $processId -Force
            Write-Output "Stopped FlowPilot $service (PID $processId)."
        } else {
            Write-Output "Left PID $processId untouched because it no longer matches FlowPilot $service."
        }
    }

    Remove-Item -LiteralPath $stateFile
}
