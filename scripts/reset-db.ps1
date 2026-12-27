<#
.SYNOPSIS
    Drops and recreates the local deltrix MySQL database in Docker and re-runs Flyway migrations.
#>
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $repoRoot ".env"

if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $key = $parts[0].Trim()
            $val = $parts[1].Trim()
            if (-not [Environment]::GetEnvironmentVariable($key)) {
                [Environment]::SetEnvironmentVariable($key, $val, "Process")
            }
        }
    }
}

$dbUrl = $env:DB_URL
$dbUser = if ($env:DB_USER) { $env:DB_USER } else { "root" }
$dbPassword = $env:DB_PASSWORD

if ([string]::IsNullOrWhiteSpace($dbUrl) -or $dbUrl -notmatch "localhost") {
    Write-Error "Refusing to reset database: DB_URL must contain 'localhost'."
    exit 1
}

if ($dbUrl -notmatch "/deltrix(\?|$)") {
    Write-Error "Refusing to reset database: DB_URL must target the local 'deltrix' database."
    exit 1
}

if ([string]::IsNullOrWhiteSpace($dbPassword)) {
    Write-Error "DB_PASSWORD is not set in environment or .env."
    exit 1
}

Push-Location $repoRoot
try {
    Write-Host "Ensuring Docker MySQL service 'db' is running and healthy..."
    docker compose up -d --wait
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to start or wait for the 'db' container."
        exit 1
    }

    Write-Host "Dropping and recreating local 'deltrix' database..."
    docker compose exec -T -e "MYSQL_PWD=$dbPassword" db mysql -u $dbUser -e "DROP DATABASE IF EXISTS deltrix; CREATE DATABASE deltrix CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to drop and recreate the 'deltrix' database."
        exit 1
    }

    Write-Host "Re-running Flyway migrations via Spring Boot..."
    $backendDir = Join-Path $repoRoot "backend"
    Push-Location $backendDir
    try {
        & .\mvnw.cmd spring-boot:run "-Dspring-boot.run.arguments=--spring.main.web-application-type=none"
        if ($LASTEXITCODE -ne 0) {
            Write-Error "Flyway migration run failed."
            exit 1
        }
    } finally {
        Pop-Location
    }

    Write-Host "Database reset and Flyway migrations completed successfully."
} finally {
    Pop-Location
}
