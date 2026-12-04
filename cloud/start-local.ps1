$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    if (!(Get-Command docker -ErrorAction SilentlyContinue)) {
        throw 'Start Docker Desktop with Docker Compose before running this script.'
    }
    docker compose version
    if ($LASTEXITCODE -ne 0) { throw 'Docker Compose is unavailable.' }
    if (!(Test-Path -LiteralPath '.env')) {
        function New-LocalPassword {
            $bytes = New-Object byte[] 24
            $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
            try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
            return [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_').TrimEnd('=')
        }
        $envPath = Join-Path $PSScriptRoot '.env'
        $config = @(
            "MYSQL_ROOT_PASSWORD=$(New-LocalPassword)"
            "MYSQL_PASSWORD=$(New-LocalPassword)"
            'MQTT_PORT=1883'
            'API_PORT=8080'
        )
        [IO.File]::WriteAllLines($envPath, $config, [Text.UTF8Encoding]::new($false))
    }
    docker compose up --build -d --wait
    if ($LASTEXITCODE -ne 0) { throw 'Cloud startup failed. Review docker compose logs.' }
    docker compose ps
    Write-Host 'Open http://127.0.0.1:8080/docs (check .env if API_PORT changed).'
} finally {
    Pop-Location
}
