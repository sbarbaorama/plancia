# Plancia - aggiornamento all'ultima versione pubblicata su GitHub
#
#   powershell -ExecutionPolicy Bypass -File aggiorna.ps1
#
# Ferma il server, scarica il codice nuovo, lo copia sopra quello vecchio e riavvia con install.ps1.
# Le cartelle data (i tuoi dati) e backups NON vengono toccate: si aggiorna solo il codice.
# Se la cartella e' un clone git (c'e' .git) usa "git pull" al posto dello scaricamento.
param(
    [string]$Repo = 'sbarbaorama/plancia',
    [string]$Branch = 'main'
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Install = Join-Path $Root 'install.ps1'

function Fail($msg) {
    Write-Host $msg -ForegroundColor Red
    Write-Host 'Il codice di prima e i tuoi dati sono rimasti com''erano. Per riavviare: powershell -ExecutionPolicy Bypass -File install.ps1'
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

# versione installata (l'ultima modifica pubblicata), se GitHub risponde
try {
    $c = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/commits/$Branch" -UseBasicParsing -Headers @{ 'User-Agent' = 'Plancia' }
    Write-Host ("Versione: " + $c.sha.Substring(0, 7) + " del " + ([datetime]$c.commit.committer.date).ToString('dd/MM/yyyy HH:mm'))
} catch { }

# --- 4. riavvia con lo script nuovo
Write-Host 'Codice aggiornato. Riavvio...' -ForegroundColor Green
& powershell -NoProfile -ExecutionPolicy Bypass -File $Install
