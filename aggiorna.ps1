# Plancia - aggiornamento all'ultima versione pubblicata su GitHub
#
#   powershell -ExecutionPolicy Bypass -File aggiorna.ps1
#
# Dall'app (Impostazioni > Versione > Aggiorna ora) parte con -Silenzioso: niente finestre, il
# registro va in data\aggiornamento.log e alla fine non si apre il browser (l'app si ricarica da sola).
#
# Ferma il server, scarica il codice nuovo, lo copia sopra quello vecchio e riavvia con install.ps1.
# Le cartelle data (i tuoi dati) e backups NON vengono toccate: si aggiorna solo il codice.
# Se la cartella e' un clone git (c'e' .git) usa "git pull" al posto dello scaricamento.
param(
    [string]$Repo = 'sbarbaorama/plancia',
    [string]$Branch = 'main',
    [switch]$Silenzioso
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Install = Join-Path $Root 'install.ps1'
$DataDir = Join-Path $Root 'data'
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
if ($Silenzioso) { Start-Transcript -Path (Join-Path $DataDir 'aggiornamento.log') -Force | Out-Null }

function Fail($msg) {
    Write-Host $msg -ForegroundColor Red
    Write-Host 'I tuoi dati sono rimasti com''erano. Per riavviare: powershell -ExecutionPolicy Bypass -File install.ps1'
    if ($Silenzioso) {
        # il server era gia' fermo? lo si riaccende con il codice che c'e'
        & powershell -NoProfile -ExecutionPolicy Bypass -File $Install -NoBrowser | Out-Null
        Stop-Transcript | Out-Null
    }
    exit 1
}

Write-Host "Aggiorno Plancia in $Root ..."

# --- 1. scarica (prima di fermare il server: se non c'e' rete non si ferma niente)
$useGit = (Test-Path (Join-Path $Root '.git')) -and (Get-Command git -ErrorAction SilentlyContinue)
$tmp = Join-Path $env:TEMP ("plancia-aggiornamento-" + [Guid]::NewGuid().ToString('N').Substring(0, 8))
if (-not $useGit) {
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $zip = Join-Path $tmp 'plancia.zip'
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri "https://github.com/$Repo/archive/refs/heads/$Branch.zip" -OutFile $zip -UseBasicParsing
        Expand-Archive -Path $zip -DestinationPath $tmp -Force
    } catch {
        Fail "Scaricamento non riuscito: $($_.Exception.Message)"
    }
    $src = Get-ChildItem -Path $tmp -Directory | Select-Object -First 1
    if (-not $src -or -not (Test-Path (Join-Path $src.FullName 'server\app.py'))) { Fail 'Il pacchetto scaricato non sembra Plancia.' }
}

# --- 2. ferma il server (il fermo viene tolto dal riavvio al punto 4)
if (Test-Path $Install) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Install -Stop | Out-Null
}

# --- 3. aggiorna il codice (data e backups esclusi)
if ($useGit) {
    Push-Location $Root
    try { git pull --ff-only; if ($LASTEXITCODE -ne 0) { Fail 'git pull non riuscito (ci sono modifiche locali?).' } }
    finally { Pop-Location }
} else {
    robocopy $src.FullName $Root /E /XD data backups .git /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { Fail "Copia dei file non riuscita (robocopy: $LASTEXITCODE)." }
    Remove-Item -Path $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

# versione installata (l'ultima modifica pubblicata): la si scrive in data\versione.json per l'app
$sha = $null; $when = $null
if ($useGit) {
    Push-Location $Root
    try { $sha = (git rev-parse HEAD).Trim(); $when = (git log -1 --format=%cI).Trim() } catch { } finally { Pop-Location }
} else {
    try {
        $c = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/commits/$Branch" -UseBasicParsing -Headers @{ 'User-Agent' = 'Plancia' }
        $sha = $c.sha; $when = $c.commit.committer.date
    } catch { }
}
if ($sha) {
    $info = @{ sha = $sha; date = "$when"; updated = (Get-Date -Format 'yyyy-MM-ddTHH:mm:ss') } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText((Join-Path $DataDir 'versione.json'), $info)
    Write-Host ("Versione: " + $sha.Substring(0, 7))
}

# --- 4. riavvia con lo script nuovo
Write-Host 'Codice aggiornato. Riavvio...' -ForegroundColor Green
if ($Silenzioso) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Install -NoBrowser
    Stop-Transcript | Out-Null
} else {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $Install
}
