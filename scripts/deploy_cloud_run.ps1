[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ProjectId,
    [Parameter(Mandatory = $true)][string]$ArtifactRepository,
    [Parameter(Mandatory = $true)][string]$SqlInstanceConnectionName,
    [Parameter(Mandatory = $true)][string]$DbUser,
    [Parameter(Mandatory = $true)][string]$DbName,
    [Parameter(Mandatory = $true)][string]$AdminEmail,
    [string]$Region = "asia-south1",
    [string]$ServiceName = "campus-study-desk",
    [string]$DbPasswordSecret = "study-assistant-db-password",
    [string]$GroqApiKeySecret = "study-assistant-groq-api-key",
    [string]$GeminiApiKeySecret = "",
    [string]$AdminPasswordSecret = "study-assistant-admin-password",
    [string]$ServiceAccount = "",
    [string]$Memory = "8Gi",
    [string]$Cpu = "4",
    [int]$Concurrency = 20,
    [int]$MinInstances = 1,
    [int]$MaxInstances = 1
)

$ErrorActionPreference = "Stop"

function Invoke-Gcloud {
    param([string[]]$Arguments)
    & gcloud @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "gcloud command failed with exit code $LASTEXITCODE."
    }
}

if (-not (Get-Command gcloud -ErrorAction SilentlyContinue)) {
    throw "Google Cloud CLI (gcloud) is not installed or not on PATH."
}

if ($AdminEmail -notmatch '^[^\s@]+@[^\s@]+\.[^\s@]+$') {
    throw "AdminEmail must be a valid email address."
}

Write-Host "Selecting Google Cloud project..."
Invoke-Gcloud @("config", "set", "project", $ProjectId)

Write-Host "Enabling required Google Cloud APIs..."
Invoke-Gcloud @(
    "services", "enable",
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "sqladmin.googleapis.com",
    "secretmanager.googleapis.com",
    "--project", $ProjectId
)

Write-Host "Checking Artifact Registry repository..."
& gcloud artifacts repositories describe $ArtifactRepository --location $Region --project $ProjectId 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Invoke-Gcloud @(
        "artifacts", "repositories", "create", $ArtifactRepository,
        "--repository-format", "docker",
        "--location", $Region,
        "--description", "Campus Study Desk container images",
        "--project", $ProjectId
    )
}

$imageTag = Get-Date -Format "yyyyMMdd-HHmmss"
$imageUri = "$Region-docker.pkg.dev/$ProjectId/$ArtifactRepository/$ServiceName`:$imageTag"

Write-Host "Building container image..."
Invoke-Gcloud @("builds", "submit", "--tag", $imageUri, "--timeout", "3600s", "--project", $ProjectId, ".")

$envVars = @(
    "APP_ENV=production",
    "SESSION_COOKIE_SECURE=1",
    "DATABASE_BACKEND=postgres",
    "VECTOR_STORE_BACKEND=postgres",
    "DB_USER=$DbUser",
    "DB_NAME=$DbName",
    "INSTANCE_UNIX_SOCKET=/cloudsql/$SqlInstanceConnectionName",
    "DB_SSLMODE=disable",
    "VECTOR_DIMENSIONS=384",
    "EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "LEGACY_EMBEDDING_MODEL=all-MiniLM-L6-v2",
    "EMBEDDING_DEVICE=cpu",
    "RERANKER_MODEL=BAAI/bge-reranker-v2-m3",
    "RERANKER_DEVICE=cpu",
    "RERANKER_MAX_LENGTH=512",
    "RERANKER_MIN_SCORE=",
    "RERANKER_WARMUP=0",
    "FIXED_CHUNK_SIZE=900",
    "FIXED_CHUNK_OVERLAP=120",
    "YOUTUBE_ENABLED=0",
    "MAX_UPLOAD_MB=30",
    "WARMUP=1",
    "AI_PROVIDER=auto",
    "GEMINI_MODEL=gemini-3.8-flash",
    "GEMINI_SUMMARY_MODEL=gemini-3.8-flash",
    "GEMINI_DETAILED_NOTES_MODEL=gemini-3.8-flash",
    "GEMINI_LECTURE_MAP_MODEL=gemini-3.8-flash",
    "GEMINI_THINKING_LEVEL=low",
    "GEMINI_TPM_BUDGET=120000",
    "GEMINI_TPD_BUDGET=1000000",
    "GEMINI_RPM_BUDGET=5",
    "GEMINI_RPD_BUDGET=100",
    "GEMINI_QUEUE_WAIT_SECONDS=120",
    "GEMINI_MAX_INFLIGHT_REQUESTS=2",
    "GEMINI_MAP_MAX_INPUT_CHARS=200000",
    "GEMINI_MAP_OUTPUT_TOKENS=7000",
    "GEMINI_SUMMARY_OUTPUT_TOKENS=2500",
    "GEMINI_DETAILED_NOTES_OUTPUT_TOKENS=6500",
    "PREGENERATE_STUDY_MATERIAL=1",
    "ADMIN_EMAIL=$AdminEmail",
    "GENERATION_JOB_WORKER_ENABLED=1",
    "GENERATION_JOB_POLL_SECONDS=1.5",
    "GENERATION_JOB_LEASE_SECONDS=300",
    "GENERATION_MAX_CONCURRENT_JOBS=2",
    "GENERATION_MAX_ACTIVE_JOBS_PER_USER=3",
    "GENERATION_MAX_ACTIVE_JOBS_TOTAL=30",
    "GROQ_DISTRIBUTED_LIMITER=1",
    "GROQ_TPM_BUDGET=6000",
    "GROQ_TPD_BUDGET=180000",
    "GROQ_RPM_BUDGET=24",
    "GROQ_RPD_BUDGET=800",
    "GROQ_QUEUE_WAIT_SECONDS=1800",
    "GROQ_DEFAULT_MAX_OUTPUT_TOKENS=900",
    "DETAILED_NOTES_BATCH_CHARS=14000"
) -join ","

$secretBindings = [System.Collections.Generic.List[string]]::new()
[void]$secretBindings.Add("DB_PASSWORD=$DbPasswordSecret`:latest")
[void]$secretBindings.Add("GROQ_API_KEY=$GroqApiKeySecret`:latest")
[void]$secretBindings.Add("ADMIN_PASSWORD=$AdminPasswordSecret`:latest")
if (-not [string]::IsNullOrWhiteSpace($GeminiApiKeySecret)) {
    [void]$secretBindings.Add("GEMINI_API_KEY=$GeminiApiKeySecret`:latest")
}
$secrets = $secretBindings -join ","

$deployArgs = @(
    "run", "deploy", $ServiceName,
    "--image", $imageUri,
    "--region", $Region,
    "--project", $ProjectId,
    "--platform", "managed",
    "--allow-unauthenticated",
    "--add-cloudsql-instances", $SqlInstanceConnectionName,
    "--set-env-vars", $envVars,
    "--set-secrets", $secrets,
    "--memory", $Memory,
    "--cpu", $Cpu,
    "--timeout", "3600",
    "--concurrency", [string]$Concurrency,
    "--min", [string]$MinInstances,
    "--max", [string]$MaxInstances,
    "--no-cpu-throttling"
)

if ($ServiceAccount) {
    $deployArgs += @("--service-account", $ServiceAccount)
}

Write-Host "Deploying a background-generation revision (PostgreSQL-backed queue and provider-aware model routing)..."
if ([string]::IsNullOrWhiteSpace($GeminiApiKeySecret)) {
    Write-Warning "Gemini is not connected for this revision. Summary and Notes will use the Groq fallback until a Gemini secret is supplied on a later deployment."
} else {
    Write-Host "Gemini API key will be loaded from Secret Manager secret '$GeminiApiKeySecret'."
}
Write-Warning "--no-cpu-throttling keeps the background worker alive between HTTP requests and can increase Cloud Run compute charges."
Invoke-Gcloud $deployArgs

Write-Host "Deployment command completed. Check the Cloud Run URL and /api/health before migrating production data."
