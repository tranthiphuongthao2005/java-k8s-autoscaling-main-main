param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("cpu", "requests", "forecast")]
    [string]$Policy,

    [Parameter(Mandatory = $true)]
    [ValidateSet("burst", "periodic", "ramp")]
    [string]$Profile,

    [ValidatePattern("^[A-Za-z0-9._-]+$")]
    [string]$Campaign = "comparison",

    [string]$PrometheusUrl = "http://localhost:9090",

    [switch]$UseLocalK6
)

$ErrorActionPreference = "Stop"

kubectl delete hpa autoscale-demo autoscale-demo-rps --ignore-not-found
if ($LASTEXITCODE -ne 0) { throw "Failed to remove existing HPAs" }
kubectl delete deployment autoscale-forecast-scaler --ignore-not-found
if ($LASTEXITCODE -ne 0) { throw "Failed to stop an existing forecast scaler" }
kubectl delete testrun autoscale-burst autoscale-periodic autoscale-ramp --ignore-not-found
if ($LASTEXITCODE -ne 0) { throw "Failed to stop an existing k6 test" }
kubectl scale deployment/autoscale-demo --replicas=1
if ($LASTEXITCODE -ne 0) { throw "Failed to reset the application replica count" }

switch ($Policy) {
    "cpu" {
        kubectl apply -f k8s/hpa-demo.yaml
    }
    "requests" {
        kubectl apply -f k8s/hpa-rps.yaml
    }
    "forecast" {
        kubectl apply -f k8s/forecast-scaler.yaml
    }
}
if ($LASTEXITCODE -ne 0) { throw "Failed to activate policy: $Policy" }

kubectl apply -f k8s/k6-comparison-script.yaml
if ($LASTEXITCODE -ne 0) { throw "Failed to apply the k6 comparison script" }

if ($UseLocalK6) {
    if (-not (Get-Command k6 -ErrorAction SilentlyContinue)) {
        throw "k6 is not installed or not on PATH. Install k6 or omit -UseLocalK6."
    }

    try {
        Invoke-RestMethod -Uri "$($PrometheusUrl.TrimEnd('/'))/api/v1/query?query=up" `
            -TimeoutSec 10 | Out-Null
    } catch {
        throw "Prometheus at '$PrometheusUrl' is not responding. Start 'kubectl port-forward svc/prometheus-operated 19090:9090' in another terminal, then rerun with -PrometheusUrl http://localhost:19090. Details: $($_.Exception.Message)"
    }

    $stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
    $resultDirectory = Join-Path "results" $Campaign
    New-Item -ItemType Directory -Force -Path $resultDirectory | Out-Null
    $prefix = Join-Path $resultDirectory "$Policy-$Profile-$stamp"
    $start = (Get-Date).ToUniversalTime().ToString("o")
    k6 run --summary-export "$prefix-summary.json" `
        --env "LOAD_PROFILE=$Profile" `
        --env "BASE_URL=http://localhost:8080" `
        load-tests\test.js
    $k6ExitCode = $LASTEXITCODE
    $end = (Get-Date).ToUniversalTime().ToString("o")

    python tools\collect-resource-samples.py `
        --prometheus-url $PrometheusUrl `
        --start $start --end $end --step 10 `
        --request-timeout-seconds 60 --retries 3 `
        --output "$prefix-resources.csv"
    if ($LASTEXITCODE -ne 0) { throw "Failed to collect Prometheus resource samples" }

    python tools\summarize-run.py `
        --summary "$prefix-summary.json" `
        --resources "$prefix-resources.csv" `
        --policy $Policy --profile $Profile `
        --output "$prefix-results.json"
    if ($LASTEXITCODE -ne 0) { throw "Failed to summarize the experiment results" }
    python tools\compare-results.py `
        --results-directory $resultDirectory `
        --output (Join-Path $resultDirectory "comparison.json")
    if ($LASTEXITCODE -ne 0) { throw "Failed to aggregate campaign results" }
    if ($k6ExitCode -ne 0) {
        Write-Warning "k6 reported a threshold failure (exit code $k6ExitCode); results were still collected."
    }
} else {
    $testManifest = "k8s/k6-test-$Profile.yaml"
    kubectl apply -f $testManifest
    if ($LASTEXITCODE -ne 0) { throw "Failed to start $Profile profile" }
    Write-Host "Started policy '$Policy' with '$Profile' profile using the k6 operator."
    Write-Host "For JSON SLO and cost reports, rerun with -UseLocalK6 and k6 installed locally."
}

Write-Host "Watch scaling: kubectl get hpa,deploy,pods -w"
if ($UseLocalK6) {
    Write-Host "Per-run data and the campaign median are under results\$Campaign."
} else {
    Write-Host "Wait for TestRun completion: kubectl get testrun -w"
}
Write-Host "Do not start another policy run until the current load test has completed."
