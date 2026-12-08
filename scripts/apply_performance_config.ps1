$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $projectRoot ".env"
if (-not (Test-Path -LiteralPath $envPath)) {
    throw "A .env file was not found. Copy .env.example to .env, set GROQ_API_KEY, then run this script."
}

$backupPath = "$envPath.backup-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
Copy-Item -LiteralPath $envPath -Destination $backupPath

# Provider routing and performance settings are changed. API keys, database URLs,
# quota values, and unrelated variables are preserved. Quiz stays on Groq.
$settings = [ordered]@{
    GROQ_SUMMARY_MODEL = "openai/gpt-oss-20b"
    GROQ_DETAILED_NOTES_MODEL = "openai/gpt-oss-20b"
    GROQ_CHAT_MODEL = "openai/gpt-oss-20b"
    GROQ_SUMMARY_REASONING_EFFORT = "low"
    GROQ_DETAILED_NOTES_REASONING_EFFORT = "low"
    GROQ_CHAT_REASONING_EFFORT = "low"
    DETAILED_NOTES_BATCH_CHARS = "14000"
    GENERATION_MAP_CONCURRENCY = "2"
    GROQ_MAX_INFLIGHT_REQUESTS = "2"
    AI_PROVIDER = "auto"
    GEMINI_MODEL = "gemini-3.8-flash"
    GEMINI_SUMMARY_MODEL = "gemini-3.8-flash"
    GEMINI_DETAILED_NOTES_MODEL = "gemini-3.8-flash"
    GEMINI_LECTURE_MAP_MODEL = "gemini-3.8-flash"
    GEMINI_THINKING_LEVEL = "low"
    PREGENERATE_STUDY_MATERIAL = "1"
}

$lines = [System.Collections.Generic.List[string]]::new()
Get-Content -LiteralPath $envPath | ForEach-Object { [void]$lines.Add($_) }
foreach ($entry in $settings.GetEnumerator()) {
    $pattern = '^\s*' + [regex]::Escape($entry.Key) + '\s*='
    $found = $false
    for ($index = 0; $index -lt $lines.Count; $index++) {
        if ($lines[$index] -match $pattern) {
            $lines[$index] = "$($entry.Key)=$($entry.Value)"
            $found = $true
        }
    }
    if (-not $found) { [void]$lines.Add("$($entry.Key)=$($entry.Value)") }
}

$utf8NoBom = New-Object -TypeName System.Text.UTF8Encoding -ArgumentList $false
[System.IO.File]::WriteAllLines($envPath, $lines, $utf8NoBom)
Write-Host "Performance settings updated. Existing .env backup: $backupPath"
Write-Host "Add GEMINI_API_KEY to .env to enable Gemini for Summary and Detailed Notes."
Write-Host "GROQ_API_KEY remains required for Chat and Quiz."
Write-Host "Restart the FastAPI server to apply the settings."
