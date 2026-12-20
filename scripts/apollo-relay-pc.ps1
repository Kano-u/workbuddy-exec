# Apollo/Moonlight PC-side relay launcher.
# Connects outbound to the WorkBuddy share gateway with wstunnel and registers
# reverse listeners on the sandbox loopback for Apollo's TCP/UDP ports.
param(
    [string]$EnvFile = "",
    [switch]$Background
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $EnvFile) {
    $EnvFile = Join-Path $RepoRoot ".state\apollo-relay\pc.env"
}

function Read-EnvFile([string]$Path) {
    $map = @{}
    if (-not (Test-Path -LiteralPath $Path)) { return $map }
    foreach ($line in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $t = $line.Trim()
        if (-not $t -or $t.StartsWith("#")) { continue }
        $idx = $t.IndexOf("=")
        if ($idx -lt 1) { continue }
        $k = $t.Substring(0, $idx).Trim()
        $v = $t.Substring($idx + 1).Trim()
        if (($v.StartsWith("'") -and $v.EndsWith("'")) -or ($v.StartsWith('"') -and $v.EndsWith('"'))) {
            $v = $v.Substring(1, $v.Length - 2)
        }
        $map[$k] = $v
    }
    return $map
}

$cfg = Read-EnvFile $EnvFile
$ShareUrl = $cfg["APOLLO_RELAY_SHARE_URL"]
if (-not $ShareUrl) {
    throw "APOLLO_RELAY_SHARE_URL is missing in $EnvFile"
}
$WstunnelExe = $cfg["WSTUNNEL_EXE"]
if (-not $WstunnelExe) {
    $WstunnelExe = Join-Path $RepoRoot ".state\apollo-relay\wstunnel.exe"
}
if (-not (Test-Path -LiteralPath $WstunnelExe)) {
    throw "wstunnel.exe not found: $WstunnelExe (set WSTUNNEL_EXE in $EnvFile)"
}
$PathPrefix = $cfg["APOLLO_RELAY_PATH_PREFIX"]
if (-not $PathPrefix) { $PathPrefix = "apollo-relay" }
$WssUrl = $cfg["APOLLO_RELAY_WSS_URL"]
if (-not $WssUrl) {
    $uri = [System.Uri]$ShareUrl
    $WssUrl = "wss://" + $uri.Authority
}

$StateDir = Split-Path -Parent $EnvFile
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
$HeaderFile = Join-Path $StateDir "wstunnel-headers.txt"

# The share gateway accepts ?sharecode=... or the __wb_rsc cookie on WebSocket
# upgrades. wstunnel has no query-string option, so exchange the share link for
# the cookie and pass it via --http-headers-file (valid 30 days).
$CurlExe = Join-Path $env:SystemRoot "System32\curl.exe"
if (-not (Test-Path -LiteralPath $CurlExe)) { $CurlExe = "curl.exe" }
$resp = & $CurlExe -s -D - -o NUL --max-time 15 $ShareUrl 2>$null
$cookieLine = ($resp | Where-Object { $_ -match '(?i)^set-cookie:\s*__wb_rsc=[^;]+' } | Select-Object -Last 1)
if (-not $cookieLine) {
    throw "failed to obtain __wb_rsc cookie from $ShareUrl"
}
$m = [regex]::Match($cookieLine, '(?i)__wb_rsc=[^;]+')
Set-Content -LiteralPath $HeaderFile -Value ("Cookie: " + $m.Value) -Encoding ASCII
Write-Host "refreshed gateway cookie"

$Tunnels = @(
    "tcp://127.0.0.1:47984:127.0.0.1:47984",
    "tcp://127.0.0.1:47989:127.0.0.1:47989",
    "tcp://127.0.0.1:48010:127.0.0.1:48010",
    "udp://127.0.0.1:47998:127.0.0.1:47998?timeout_sec=0",
    "udp://127.0.0.1:47999:127.0.0.1:47999?timeout_sec=0",
    "udp://127.0.0.1:48000:127.0.0.1:48000?timeout_sec=0",
    "udp://127.0.0.1:48002:127.0.0.1:48002?timeout_sec=0"
)
$argsList = @("client")
foreach ($t in $Tunnels) { $argsList += @("-R", $t) }
$argsList += @(
    "-c", "2",
    "-P", $PathPrefix,
    "--http-headers-file", $HeaderFile,
    "--log-lvl", "INFO",
    "--websocket-ping-frequency", "10s",
    "--connection-retry-max-backoff", "5s",
    "--reverse-tunnel-connection-retry-max-backoff", "5s",
    $WssUrl
)

if ($Background) {
    $logOut = Join-Path $StateDir "wstunnel.log"
    $logErr = Join-Path $StateDir "wstunnel.err.log"
    $proc = Start-Process -FilePath $WstunnelExe -ArgumentList $argsList -WindowStyle Hidden -RedirectStandardOutput $logOut -RedirectStandardError $logErr -PassThru
    Set-Content -LiteralPath (Join-Path $StateDir "wstunnel.pid") -Value $proc.Id -Encoding ASCII
    Write-Host "apollo-relay started in background pid=$($proc.Id), log=$logOut"
} else {
    & $WstunnelExe @argsList
}
