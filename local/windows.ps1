param(
    [ValidateSet('up', 'status', 'check', 'test', 'test-bot', 'logs', 'down', 'config')]
    [string]$Action = 'status',
    [string[]]$Extra = @()
)
$ErrorActionPreference = 'Stop'
# Never start Docker Desktop or reuse the user's default Docker context.
$distribution = 'InfinityBoost-Local'
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    wsl.exe --distribution $distribution --user root --exec /bin/sh local/engine.sh $Action @Extra
    if ($LASTEXITCODE -ne 0) { throw "Local environment exited with code $LASTEXITCODE" }
    if ($Action -in @('up', 'check')) {
        foreach ($endpoint in @('13000/api/health', '13000/api/local/profiles', '13001/api/health', '19090/-/ready')) {
            $url = "http://127.0.0.1:$endpoint"
            for ($attempt = 0; $attempt -lt 10; $attempt++) {
                try {
                    $response = Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 3
                    if ($response.StatusCode -eq 200) { break }
                } catch {
                    if ($attempt -eq 9) { throw "Windows cannot reach $url" }
                }
                Start-Sleep -Seconds 1
            }
            if ($attempt -eq 10) { throw "Windows cannot reach $url" }
            Write-Output "Windows OK $url"
        }
    }
} finally {
    Pop-Location
}
