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

$runner = Join-Path $PSScriptRoot "tools/experiment.py"
$runnerArgs = @(
    "--policy", $Policy.ToLowerInvariant(),
    "--profile", $Profile.ToLowerInvariant(),
    "--campaign=$Campaign",
    "--prometheus-url", $PrometheusUrl
)
if ($UseLocalK6) { $runnerArgs += "--local" }
python $runner @runnerArgs
if ($LASTEXITCODE -ne 0) { throw "Experiment did not complete. See the run metadata and error above." }
