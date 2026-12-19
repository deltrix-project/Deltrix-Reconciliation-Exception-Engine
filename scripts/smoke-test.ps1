param(
    [string]$BaseUrl = "http://localhost:8080",
    [long]$ClientId = 1,
    [string]$Period = "2026-11"
)

$ErrorActionPreference = "Stop"

$email = if ($env:SMOKE_EMAIL) { $env:SMOKE_EMAIL } else { "preparer@deltrix.local" }
$password = if ($env:SMOKE_PASSWORD) { $env:SMOKE_PASSWORD } else { "deltrix-dev-2026" }

function Invoke-CurlJson {
    param(
        [string]$Method,
        [string]$Url,
        [string]$Body,
        [string]$Token
    )
    $args = @("-s", "-S", "-w", "`n%{http_code}", "-X", $Method, $Url, "-H", "Content-Type: application/json")
    if ($Token) {
        $args += @("-H", "Authorization: Bearer $Token")
    }
    $bodyFile = $null
    if ($Body) {
        $bodyFile = [System.IO.Path]::GetTempFileName()
        [System.IO.File]::WriteAllText($bodyFile, $Body, [System.Text.UTF8Encoding]::new($false))
        $args += @("--data-binary", "@$bodyFile")
    }
    try {
        $raw = & curl.exe @args
    } finally {
        if ($bodyFile -and (Test-Path $bodyFile)) {
            Remove-Item -Force $bodyFile
        }
    }
    $lines = $raw -split "`r?`n"
    $status = [int]$lines[-1]
    $jsonText = ($lines[0..($lines.Count - 2)] -join "`n")
    return [PSCustomObject]@{
        Status = $status
        Body   = ($jsonText | ConvertFrom-Json)
    }
}

$tmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("deltrix-smoke-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Path $tmpDir | Out-Null

try {
    # 1. Health check
    $health = Invoke-CurlJson -Method "GET" -Url "$BaseUrl/actuator/health"
    if ($health.Status -ne 200 -or $health.Body.status -ne "UP") {
        throw "Health check failed: HTTP $($health.Status)"
    }
    Write-Host "[PASS] Health check: status=$($health.Body.status) (HTTP $($health.Status))"

    # 2. Login (never print token or password)
    $loginPayload = (@{ email = $email; password = $password } | ConvertTo-Json -Compress)
    $login = Invoke-CurlJson -Method "POST" -Url "$BaseUrl/api/auth/login" -Body $loginPayload
    if ($login.Status -ne 200 -or -not $login.Body.token) {
        throw "Login failed: HTTP $($login.Status)"
    }
    $token = $login.Body.token
    Write-Host "[PASS] Login succeeded (role=$($login.Body.role), HTTP $($login.Status))"

    # 3. Write temp CSVs (exact match, typo invoice -> REVIEW, missing invoice -> case)
    $booksPath = Join-Path $tmpDir "books.csv"
    $supplierPath = Join-Path $tmpDir "supplier.csv"

    @"
id,vendor,invoice,date,amount
1,VND-101,INV/1001,2026-11-05,1000.00
2,VND-102,INV-2001,2026-11-06,500.00
3,VND-103,INV-3001,2026-11-07,250.00
"@ | Set-Content -Path $booksPath -Encoding UTF8

    @"
id,vendor,invoice,date,amount
10,VND-101,INV-1001,2026-11-05,1000.00
11,VND-102,INV-2009,2026-11-06,500.00
"@ | Set-Content -Path $supplierPath -Encoding UTF8

    # 4. Upload books CSV
    $booksUploadRaw = & curl.exe -s -S -w "`n%{http_code}" -X POST "$BaseUrl/api/imports" `
        -H "Authorization: Bearer $token" `
        -F "file=@$booksPath" -F "source=BOOKS" -F "clientId=$ClientId" -F "period=$Period"
    $booksLines = $booksUploadRaw -split "`r?`n"
    $booksStatus = [int]$booksLines[-1]
    $booksJson = ($booksLines[0..($booksLines.Count - 2)] -join "`n") | ConvertFrom-Json
    if ($booksStatus -ne 200) { throw "Books upload failed: HTTP $booksStatus" }
    Write-Host "[PASS] Upload BOOKS: importId=$($booksJson.importId), validRows=$($booksJson.validRows), duplicate=$($booksJson.duplicate) (HTTP $booksStatus)"

    # 5. Upload supplier CSV
    $supUploadRaw = & curl.exe -s -S -w "`n%{http_code}" -X POST "$BaseUrl/api/imports" `
        -H "Authorization: Bearer $token" `
        -F "file=@$supplierPath" -F "source=SUPPLIER" -F "clientId=$ClientId" -F "period=$Period"
    $supLines = $supUploadRaw -split "`r?`n"
    $supStatus = [int]$supLines[-1]
    $supJson = ($supLines[0..($supLines.Count - 2)] -join "`n") | ConvertFrom-Json
    if ($supStatus -ne 200) { throw "Supplier upload failed: HTTP $supStatus" }
    Write-Host "[PASS] Upload SUPPLIER: importId=$($supJson.importId), validRows=$($supJson.validRows), duplicate=$($supJson.duplicate) (HTTP $supStatus)"

    # 6. Duplicate upload check
    $dupUploadRaw = & curl.exe -s -S -w "`n%{http_code}" -X POST "$BaseUrl/api/imports" `
        -H "Authorization: Bearer $token" `
        -F "file=@$booksPath" -F "source=BOOKS" -F "clientId=$ClientId" -F "period=$Period"
    $dupLines = $dupUploadRaw -split "`r?`n"
    $dupStatus = [int]$dupLines[-1]
    $dupJson = ($dupLines[0..($dupLines.Count - 2)] -join "`n") | ConvertFrom-Json
    if ($dupStatus -ne 200 -or $dupJson.duplicate -ne $true) {
        throw "Duplicate upload check failed: HTTP $dupStatus, duplicate=$($dupJson.duplicate)"
    }
    Write-Host "[PASS] Re-upload BOOKS: duplicate=$($dupJson.duplicate), importId=$($dupJson.importId) (HTTP $dupStatus)"

    # 7. Create reconciliation
    $recPayload = (@{ clientId = $ClientId; period = $Period } | ConvertTo-Json -Compress)
    $rec = Invoke-CurlJson -Method "POST" -Url "$BaseUrl/api/reconciliations" -Body $recPayload -Token $token
    if ($rec.Status -ne 200) { throw "Reconciliation failed: HTTP $($rec.Status)" }
    $recId = $rec.Body.reconciliationId
    Write-Host "[PASS] Reconcile: id=$recId, mode=$($rec.Body.mode), accepted=$($rec.Body.accepted), review=$($rec.Body.review), rejected=$($rec.Body.rejected), unmatched=$($rec.Body.unmatched) (HTTP $($rec.Status))"

    # 8. List pairs per zone
    foreach ($zone in @("ACCEPT", "REVIEW", "REJECT", "UNMATCHED")) {
        $pairs = Invoke-CurlJson -Method "GET" -Url "$BaseUrl/api/reconciliations/$recId/pairs?zone=$zone" -Token $token
        if ($pairs.Status -ne 200) { throw "Pairs query for $zone failed: HTTP $($pairs.Status)" }
        $count = @($pairs.Body).Count
        Write-Host "[PASS] Pairs zone=${zone}: count=$count (HTTP $($pairs.Status))"
    }

    # 9. List cases
    $cases = Invoke-CurlJson -Method "GET" -Url "$BaseUrl/api/cases?sort=priority&clientId=$ClientId" -Token $token
    if ($cases.Status -ne 200) { throw "Cases query failed: HTTP $($cases.Status)" }
    $caseCount = @($cases.Body).Count
    Write-Host "[PASS] Worklist cases: count=$caseCount (HTTP $($cases.Status))"
}
finally {
    if (Test-Path $tmpDir) {
        Remove-Item -Recurse -Force $tmpDir
    }
}
