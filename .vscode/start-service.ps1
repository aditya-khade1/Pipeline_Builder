param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("backend", "frontend")]
    [string]$Service
)

$ErrorActionPreference = "Stop"
$workspace = Split-Path -Parent $PSScriptRoot
$stateFile = Join-Path $PSScriptRoot "flowpilot-$Service.pid"

if ($Service -eq "backend") {
    $port = 8000
    $readyMarker = "FLOWPILOT_BACKEND_READY"
    $url = "http://127.0.0.1:8000/health"
    $workingDirectory = Join-Path $workspace "backend"
} else {
    $port = 5173
    $readyMarker = "FLOWPILOT_FRONTEND_READY"
    $url = "http://127.0.0.1:5173"
    $workingDirectory = Join-Path $workspace "frontend"
}

function Test-FlowPilotReady {
    try {
        if ($Service -eq "backend") {
            $health = Invoke-RestMethod -Uri $url -TimeoutSec 3
            return $health.status -eq "ok"
        }

        $page = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 3
        if ($page.StatusCode -ne 200 -or $page.Content -notmatch 'static/js/bundle\.js') {
            return $false
        }
        $bundle = Invoke-WebRequest -Uri "$url/static/js/bundle.js" -UseBasicParsing -TimeoutSec 5
        return $bundle.StatusCode -eq 200 -and $bundle.Content.Contains("FlowPilot")
    } catch {
        return $false
    }
}

function Save-ProcessId([int]$ProcessId) {
    Set-Content -LiteralPath $stateFile -Value $ProcessId -Encoding ASCII
}

$listener = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue |
    Select-Object -First 1

if ($listener) {
    if (-not (Test-FlowPilotReady)) {
        throw "Port $port is already occupied by a service that did not pass the FlowPilot readiness check."
    }

    $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
    $commandLine = [string]$processInfo.CommandLine
    $recognized = if ($Service -eq "backend") {
        $commandLine -match "(?i)-m\s+uvicorn\s+main:app"
    } else {
        $commandLine -match "(?i)react-scripts[\\/]+scripts[\\/]+start\.js"
    }
    if ($recognized) {
        Save-ProcessId $listener.OwningProcess
    } else {
        Write-Output "Reusing the verified FlowPilot service on port $port; it is not owned by this workspace."
    }
    Write-Output $readyMarker
    if ($recognized) {
        Wait-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
        if ((Test-Path $stateFile) -and (Get-Content -LiteralPath $stateFile -Raw).Trim() -eq [string]$listener.OwningProcess) {
            Remove-Item -LiteralPath $stateFile
        }
    }
    return
}

if ($Service -eq "backend") {
    $python = Join-Path $workspace ".venv\Scripts\python.exe"
    if (-not (Test-Path $python)) {
        $python = (Get-Command python.exe -ErrorAction Stop).Source
    }
    if ([string]::IsNullOrWhiteSpace($env:FLOWPILOT_JWT_SECRET)) {
        $env:FLOWPILOT_JWT_SECRET = (& $python -c "import secrets; print(secrets.token_urlsafe(48))").Trim()
    }
    if ([string]::IsNullOrWhiteSpace($env:FLOWPILOT_AI_PROVIDER)) {
        $env:FLOWPILOT_AI_PROVIDER = "mock"
    }
    $process = Start-Process `
        -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000") `
        -WorkingDirectory $workingDirectory `
        -PassThru `
        -NoNewWindow
} else {
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    $startScript = Join-Path $workingDirectory "node_modules\react-scripts\scripts\start.js"
    if (-not (Test-Path $startScript)) {
        throw "Frontend dependencies are missing. Run npm install in the frontend folder first."
    }
    $env:PORT = "5173"
    $env:REACT_APP_API_URL = "http://localhost:8000"
    $env:BROWSER = "none"
    $process = Start-Process `
        -FilePath $node `
        -ArgumentList @("node_modules/react-scripts/scripts/start.js") `
        -WorkingDirectory $workingDirectory `
        -PassThru `
        -NoNewWindow
}

Save-ProcessId $process.Id
Write-Output "Waiting for FlowPilot $Service on port $port..."
$deadline = (Get-Date).AddSeconds(120)
while ((Get-Date) -lt $deadline) {
    $process.Refresh()
    if ($process.HasExited) {
        Remove-Item -LiteralPath $stateFile -ErrorAction SilentlyContinue
        throw "FlowPilot $Service exited before becoming ready. Review the service output in this task terminal."
    }
    if (Test-FlowPilotReady) {
        Write-Output "$readyMarker"
        Write-Output "FlowPilot $Service is running in this task terminal. Shift+F5 stops it."
        Wait-Process -Id $process.Id -ErrorAction SilentlyContinue
        if ((Test-Path $stateFile) -and (Get-Content -LiteralPath $stateFile -Raw).Trim() -eq [string]$process.Id) {
            Remove-Item -LiteralPath $stateFile
        }
        return
    }
    Start-Sleep -Seconds 1
}

if (-not $process.HasExited) {
    Stop-Process -Id $process.Id -Force
}
Remove-Item -LiteralPath $stateFile -ErrorAction SilentlyContinue
throw "FlowPilot $Service did not become ready within 120 seconds. Review the service output in this task terminal."
