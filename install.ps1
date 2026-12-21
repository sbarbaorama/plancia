# Plancia - installazione su Windows (non servono diritti di amministratore)
#
#   powershell -ExecutionPolicy Bypass -File install.ps1             installa, (ri)avvia e apre il browser
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Stop       ferma il server fino al prossimo riavvio del PC
#   powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall  ferma il server, toglie l'avvio automatico e l'icona sul Desktop
#   powershell -ExecutionPolicy Bypass -File aggiorna.ps1            scarica l'ultima versione da GitHub e riavvia (i dati restano)
#
# Il server parte da solo quando entri in Windows e viene ricontrollato ogni 5 minuti: se si e' fermato
# (errore, chiusura per sbaglio) riparte senza che tu debba fare niente. Lo fa un'attivita' pianificata
# di Windows chiamata "Plancia" (Utilita' di pianificazione); se non si riesce a crearla si usa il
# collegamento nella cartella Esecuzione automatica, come nelle versioni precedenti.
#
# I dati (cartella data) e i backup non vengono mai cancellati da questo script.
param(
    [switch]$Uninstall,
    [switch]$Stop,
    [int]$Port = 8770,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DataDir = Join-Path $Root 'data'
$StopFile = Join-Path $DataDir 'FERMO'
$TaskName = 'Plancia'
$StartupLink = Join-Path ([Environment]::GetFolderPath('Startup')) 'Plancia.lnk'
$LocalLink = Join-Path $Root 'Avvia Plancia.lnk'
# icona "Plancia" sul Desktop (anche se il Desktop e' dentro OneDrive): apre Plancia nel browser predefinito
$DesktopLink = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Plancia.url'
$Url = "http://127.0.0.1:$Port"

function Get-PlanciaTask {
    Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
}

function Stop-Plancia([switch]$Quiet) {
    if (Get-PlanciaTask) { Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue }
    $procs = @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.CommandLine -like '*server.app*' -and $_.CommandLine -like "*--port $Port*" })
    foreach ($p in $procs) {
        Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
        if (-not $Quiet) { Write-Host "Server fermato (PID $($p.ProcessId))." }
    }
    if (-not $procs -and -not $Quiet) { Write-Host 'Nessun server Plancia in esecuzione su questa porta.' }
}

if ($Stop) {
    # Il fermo vale fino al prossimo riavvio del PC: i controlli automatici lo rispettano.
    New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
    Set-Content -Path $StopFile -Value "Fermato con install.ps1 -Stop il $(Get-Date -Format 'yyyy-MM-dd HH:mm')" -Encoding UTF8
    Stop-Plancia
    Write-Host 'Plancia resta ferma fino al prossimo riavvio del PC.'
    Write-Host 'Per riavviarla prima: install.ps1 (senza opzioni) oppure il collegamento "Avvia Plancia" nella cartella.'
    exit 0
}

if ($Uninstall) {
    Stop-Plancia
    if (Get-PlanciaTask) {
        Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
        Write-Host "Attivita' pianificata '$TaskName' rimossa."
    }
    # lettore del calendario di Outlook (se attivato): si ferma e si toglie dall'avvio automatico
    $olVbs = Join-Path ([Environment]::GetFolderPath('Startup')) 'Plancia Outlook.vbs'
    if (Test-Path $olVbs) {
        Set-Content -Path (Join-Path $DataDir 'outlook_stop') -Value 'stop'
        Remove-Item $olVbs -Force
        Write-Host "Rimosso: $olVbs"
    }
    foreach ($link in @($StartupLink, $LocalLink, $DesktopLink)) {
        if (Test-Path $link) { Remove-Item $link -Force; Write-Host "Rimosso: $link" }
    }
    if (Test-Path $StopFile) { Remove-Item $StopFile -Force }
    Write-Host 'Avvio automatico rimosso. I dati in data\ e i backup sono rimasti dove erano.'
    exit 0
}

# --- 0. Va lanciato come l'utente che usa Windows (e Outlook), non con un altro account amministratore:
# altrimenti Plancia gira come un altro utente e non puo' leggere il calendario di Outlook (errore 80080005).
$me = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin = ([Security.Principal.WindowsPrincipal]$me).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$sessionId = [Diagnostics.Process]::GetCurrentProcess().SessionId
$desktopOwner = ''
try {
    $ex = Get-CimInstance Win32_Process -Filter "Name='explorer.exe'" -ErrorAction Stop | Where-Object { $_.SessionId -eq $sessionId } | Select-Object -First 1
    if ($ex) {
        $o = Invoke-CimMethod -InputObject $ex -MethodName GetOwner -ErrorAction Stop
        if ($o.User) { $desktopOwner = "$($o.Domain)\$($o.User)" }
    }
} catch { }
if ($desktopOwner -and ($desktopOwner -ne $me.Name)) {
    Write-Host ''
    Write-Host "Questo PowerShell gira come '$($me.Name)', ma Windows e Outlook sono di '$desktopOwner'." -ForegroundColor Red
    Write-Host 'Plancia va installata come il tuo utente: chiudi questa finestra e apri un PowerShell normale' -ForegroundColor Red
    Write-Host '(NON "Esegui come amministratore"), poi rilancia lo stesso comando.' -ForegroundColor Red
    Write-Host ''
    Write-Host "Se prima hai installato Plancia come '$($me.Name)', da QUESTA finestra togli quell'installazione con:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$($MyInvocation.MyCommand.Path)`" -Uninstall" -ForegroundColor Yellow
    exit 1
}
if ($isAdmin -and -not $Uninstall -and -not $Stop) {
    Write-Host 'Nota: PowerShell e'' aperto "come amministratore". Non serve: Plancia partira'' comunque con i permessi normali.' -ForegroundColor Yellow
}

# --- 1. Python 3.11 o successivo
$probe = "import sys, pathlib; print(sys.version_info >= (3, 11)); print(pathlib.Path(sys.executable).with_name('pythonw.exe'))"
$info = $null
foreach ($cmd in @(@('py', '-3'), @('python'))) {
    if (-not (Get-Command $cmd[0] -ErrorAction SilentlyContinue)) { continue }
    $exe = $cmd[0]
    $cmdArgs = @($cmd | Select-Object -Skip 1) + @('-c', $probe)
    try { $out = @(& $exe @cmdArgs 2>$null) } catch { $out = @() }
    if ($LASTEXITCODE -eq 0 -and $out.Count -ge 2) { $info = $out; break }
}
if (-not $info) {
    Write-Host 'Python non trovato. Installa Python 3.11 o successivo da https://www.python.org/downloads/' -ForegroundColor Red
    Write-Host "(durante l'installazione spunta 'Add python.exe to PATH'), poi rilancia questo script."
    exit 1
}
if ($info[0] -ne 'True') {
    Write-Host 'Serve Python 3.11 o successivo. Aggiornalo da https://www.python.org/downloads/' -ForegroundColor Red
    exit 1
}
$pythonw = $info[1]
if (-not (Test-Path $pythonw)) {
    Write-Host "pythonw.exe non trovato accanto a python.exe ($pythonw)." -ForegroundColor Red
    exit 1
}

# --- 1b. Componente per i backup cifrati (facoltativo: senza, i backup restano in chiaro)
$python = Join-Path (Split-Path -Parent $pythonw) 'python.exe'
if (Test-Path $python) {
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $python -c "import cryptography" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Installo il componente per i backup cifrati (cryptography)...'
        & $python -m pip install --user --quiet --disable-pip-version-check cryptography 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Host 'Componente non installato: i backup cifrati non saranno disponibili (il resto funziona).' -ForegroundColor Yellow
        }
    }
    $ErrorActionPreference = $old
}

# --- 2. Argomenti del server
$serverArgs = @('-m', 'server.app', '--port', "$Port")
$argLine = ($serverArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
# l'avvio automatico usa --auto: rispetta il fermo chiesto con -Stop
$autoArgLine = "$argLine --auto"

# --- 3. Avvio automatico: attivita' pianificata (all'accesso e controllo ogni 5 minuti)
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
$user = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
$taskOk = $false
try {
    $action = New-ScheduledTaskAction -Execute $pythonw -Argument $autoArgLine -WorkingDirectory $Root
    $atLogon = New-ScheduledTaskTrigger -AtLogOn -User $user
    # da subito e poi ogni 5 minuti, per sempre: se il server e' gia' attivo il controllo non fa niente
    $check = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
        -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1)
    $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($atLogon, $check) -Settings $settings `
        -Principal $principal -Description 'Plancia: avvia il server quando entri in Windows e lo riavvia se si ferma.' -Force | Out-Null
    $taskOk = $true
    # il vecchio collegamento nell'avvio automatico non serve piu' (farebbe un doppio avvio)
    if (Test-Path $StartupLink) { Remove-Item $StartupLink -Force }
    Write-Host "Avvio automatico: attivita' pianificata '$TaskName' (all'accesso, con controllo ogni 5 minuti)."
} catch {
    Write-Host "Attivita' pianificata non creata ($($_.Exception.Message))." -ForegroundColor Yellow
    Write-Host 'Uso il collegamento nella cartella Esecuzione automatica: il server parte all''accesso ma non viene ricontrollato.' -ForegroundColor Yellow
}

# collegamenti: "Avvia Plancia" nella cartella (avvio a mano, toglie il fermo) e, se serve, quello nell'avvio automatico
$shell = New-Object -ComObject WScript.Shell
$links = @(@{ Path = $LocalLink; Args = $argLine })
if (-not $taskOk) { $links += @{ Path = $StartupLink; Args = $autoArgLine } }
foreach ($l in $links) {
    $lnk = $shell.CreateShortcut($l.Path)
    $lnk.TargetPath = $pythonw
    $lnk.Arguments = $l.Args
    $lnk.WorkingDirectory = $Root
    $lnk.IconLocation = "$pythonw,0"
    $lnk.Description = 'Plancia - server'
    $lnk.Save()
}

# icona sul Desktop: un collegamento web con l'icona di Plancia
try {
    $ico = Join-Path $Root 'web\icons\plancia.ico'
    $content = @('[InternetShortcut]', "URL=$Url/#/oggi", "IconFile=$ico", 'IconIndex=0') -join "`r`n"
    Set-Content -Path $DesktopLink -Value $content -Encoding Default
    Write-Host "Icona sul Desktop: $DesktopLink"
} catch {
    Write-Host "Icona sul Desktop non creata ($($_.Exception.Message))." -ForegroundColor Yellow
}

# --- 4. (Ri)avvio: si ferma il server in esecuzione, cosi' dopo un aggiornamento parte la versione nuova
Stop-Plancia -Quiet
if (Test-Path $StopFile) { Remove-Item $StopFile -Force }
Start-Sleep -Milliseconds 500
if ($taskOk) {
    Start-ScheduledTask -TaskName $TaskName
} else {
    Start-Process -FilePath $pythonw -ArgumentList $serverArgs -WorkingDirectory $Root -WindowStyle Hidden
}
$ok = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        Invoke-WebRequest -Uri "$Url/api/session" -UseBasicParsing -TimeoutSec 2 | Out-Null
        $ok = $true
        break
    } catch { }
}
if (-not $ok) {
    Write-Host "Il server non risponde. Controlla il log: $(Join-Path $DataDir 'server.log')" -ForegroundColor Red
    exit 1
}

Write-Host ''
Write-Host "Plancia e' attiva su $Url" -ForegroundColor Green
if (-not $NoBrowser) {
    Write-Host 'Per aprirla: icona "Plancia" sul Desktop (o il link qui sopra nel browser).'
    Start-Process $Url
}
