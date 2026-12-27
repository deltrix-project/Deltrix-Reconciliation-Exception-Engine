param(
    [int]$Seed = 42,
    [int]$BooksCount = 60000,
    [string]$Difficulty = "realistic",
    [string]$DataDir = "ml\data\v3",
    [string]$ArtifactDir = "ml\artifacts\v3",
    [string]$LogFile = "ml\data\v3\pipeline_v3.log"
)

$ErrorActionPreference = "Stop"
$SplitsDir = Join-Path $DataDir "splits"
$Manifest = Join-Path $DataDir "manifest.json"

New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
New-Item -ItemType Directory -Force -Path $ArtifactDir | Out-Null

$Steps = @(
    @("1. Generate v3 dataset", "python -B ml\generate_v3.py --seed $Seed --books-count $BooksCount --output-dir $DataDir --difficulty $Difficulty"),
    @("2. Split v3 dataset (temporal + vendor + calibration/tuning + test)", "python -B ml\split_dataset_v3.py --data-dir $DataDir --output-dir $SplitsDir --seed $Seed"),
    @("3. Verify zero leakage across splits", "python -B ml\check_leakage_v3.py --splits-dir $SplitsDir"),
    @("4. Train, CV, calibrate, and tune thresholds on train/val only", "python -B ml\train_v3.py --splits-dir $SplitsDir --artifact-dir $ArtifactDir --manifest $Manifest --seed $Seed"),
    @("5. Evaluate once on sealed test and generate docs/evaluation_v3.md", "python -B ml\evaluate_v3.py --splits-dir $SplitsDir --v3-artifacts $ArtifactDir --manifest $Manifest --seed $Seed")
)

$LogLines = @("Deltrix ML v3 Pipeline Run (Seed=$Seed, BooksCount=$BooksCount, Difficulty=$Difficulty)", "Started: $(Get-Date -Format o)", "")

foreach ($Step in $Steps) {
    $Title = $Step[0]
    $Cmd = $Step[1]
    Write-Host "=== $Title ==="
    $LogLines += "=== $Title ==="
    $LogLines += "Command: $Cmd"
    $Output = Invoke-Expression $Cmd 2>&1 | Out-String
    Write-Host $Output
    $LogLines += $Output
    if ($LASTEXITCODE -ne 0) {
        $LogLines | Set-Content -Path $LogFile -Encoding UTF8
        throw "Pipeline failed at step: $Title (exit code $LASTEXITCODE)"
    }
}

$LogLines += "Completed: $(Get-Date -Format o)"
$LogLines | Set-Content -Path $LogFile -Encoding UTF8
Write-Host "Pipeline finished successfully. Log saved to $LogFile"
