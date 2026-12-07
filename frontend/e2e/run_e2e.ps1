$ErrorActionPreference = "Stop"

$RootDir = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$MockScript = Join-Path $PSScriptRoot "mock_supabase_server.py"

$mockProc = $null
$apiProc = $null
$webProc = $null
$e2eExit = 1

try {
  if (-not $env:GRAMLENS_TEST_DATABASE_URL) {
    throw "GRAMLENS_TEST_DATABASE_URL must be set to a disposable validation database before running E2E."
  }

  $psiMock = New-Object System.Diagnostics.ProcessStartInfo
  $psiMock.FileName = $VenvPython
  $psiMock.Arguments = $MockScript
  $psiMock.WorkingDirectory = $BackendDir
  $psiMock.Environment["DATABASE_URL"] = $env:GRAMLENS_TEST_DATABASE_URL
  $psiMock.UseShellExecute = $false
  $mockProc = [System.Diagnostics.Process]::Start($psiMock)

  # Readiness check 1: Wait for mock Supabase + JWKS endpoint before starting FastAPI/Playwright
  $jwksReady = $false
  for ($i = 0; $i -lt 30; $i++) {
    if ($mockProc.HasExited) {
      throw "Mock Supabase server exited prematurely with code $($mockProc.ExitCode)."
    }
    try {
      $rJwks = Invoke-WebRequest -Uri "http://127.0.0.1:5179/auth/v1/.well-known/jwks.json" -UseBasicParsing -TimeoutSec 2
      if ($rJwks.StatusCode -eq 200) {
        $jwksReady = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $jwksReady) {
    throw "Timed out waiting for Mock Supabase JWKS endpoint at http://127.0.0.1:5179/auth/v1/.well-known/jwks.json."
  }

  $psiApi = New-Object System.Diagnostics.ProcessStartInfo
  $psiApi.FileName = $VenvPython
  $psiApi.Arguments = "-m uvicorn app.main:app --host 127.0.0.1 --port 8000"
  $psiApi.WorkingDirectory = $BackendDir
  if ($env:GRAMLENS_TEST_DATABASE_URL) {
    $psiApi.Environment["DATABASE_URL"] = $env:GRAMLENS_TEST_DATABASE_URL
  }
  $psiApi.Environment["API_RATE_LIMIT_REQUESTS"] = "100000"
  $psiApi.Environment["SUPABASE_URL"] = "http://127.0.0.1:5179"
  $psiApi.Environment["SUPABASE_JWKS_URL"] = "http://127.0.0.1:5179/auth/v1/.well-known/jwks.json"
  $psiApi.Environment["SUPABASE_JWT_ISSUER"] = "http://127.0.0.1:5179/auth/v1"
  $psiApi.Environment["DEV_LOCAL_AUTH_ENABLED"] = "false"
  $psiApi.Environment["PLATFORM_OWNER_REQUIRE_MFA"] = "true"
  $psiApi.Environment["CORS_ORIGINS"] = "http://127.0.0.1:5175,http://localhost:5175"
  $psiApi.UseShellExecute = $false
  $apiProc = [System.Diagnostics.Process]::Start($psiApi)

  $psiWeb = New-Object System.Diagnostics.ProcessStartInfo
  $psiWeb.FileName = "cmd.exe"
  $psiWeb.Arguments = "/c npm --prefix frontend run dev -- --host 127.0.0.1 --port 5175 --strictPort"
  $psiWeb.WorkingDirectory = $RootDir
  $psiWeb.Environment["VITE_API_BASE_URL"] = "http://127.0.0.1:8000/api/v1"
  $psiWeb.Environment["VITE_SUPABASE_URL"] = "http://127.0.0.1:5179"
  $psiWeb.Environment["VITE_SUPABASE_ANON_KEY"] = "e2e-mock-anon-key"
  $psiWeb.Environment["VITE_DEMO_EMAIL"] = "demo@e2e.gramlens.test"
  $psiWeb.Environment["VITE_DEMO_PASSWORD"] = "e2e-demo-password"
  $psiWeb.UseShellExecute = $false
  $webProc = [System.Diagnostics.Process]::Start($psiWeb)

  # Readiness check 2: Wait for FastAPI and Vite endpoints
  $servicesReady = $false
  for ($i = 0; $i -lt 40; $i++) {
    try {
      $rApi = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/health" -UseBasicParsing -TimeoutSec 2
      $rWeb = Invoke-WebRequest -Uri "http://127.0.0.1:5175/" -UseBasicParsing -TimeoutSec 2
      if ($rApi.StatusCode -eq 200 -and $rWeb.StatusCode -eq 200) {
        $servicesReady = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 500
    }
  }
  if (-not $servicesReady) {
    throw "Timed out waiting for FastAPI (:8000) and Vite (:5175) to become ready."
  }

  Push-Location $FrontendDir
  $prevPlaywrightBaseUrl = $env:PLAYWRIGHT_BASE_URL
  $env:PLAYWRIGHT_BASE_URL = "http://127.0.0.1:5175"
  try {
    & npx playwright test e2e/foundation.spec.ts e2e/geo_workspace.spec.ts
    if ($LASTEXITCODE -ne 0) {
      $e2eExit = $LASTEXITCODE
    } else {
      & npx playwright test e2e/infra_workspace.spec.ts e2e/assessment_profiles.spec.ts e2e/accessibility_workspace.spec.ts e2e/gap_intelligence.spec.ts e2e/recommendations_simulation.spec.ts e2e/planning_monitoring_reporting.spec.ts
      $e2eExit = $LASTEXITCODE
    }
  } finally {
    if ($null -eq $prevPlaywrightBaseUrl) {
      Remove-Item Env:PLAYWRIGHT_BASE_URL -ErrorAction SilentlyContinue
    } else {
      $env:PLAYWRIGHT_BASE_URL = $prevPlaywrightBaseUrl
    }
    Pop-Location
  }
} finally {
  try {
    Invoke-WebRequest -Method POST -Uri "http://127.0.0.1:5179/e2e/cleanup" -UseBasicParsing -TimeoutSec 5 | Out-Null
  } catch {}
  foreach ($proc in @($webProc, $apiProc, $mockProc)) {
    if ($proc -and -not $proc.HasExited) {
      cmd /c "taskkill /PID $($proc.Id) /T /F" | Out-Null
    }
  }
}

exit $e2eExit
