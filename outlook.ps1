# Plancia - legge il calendario di Outlook classico (COM) e lo scrive in un file JSON per Plancia.
# Legge soltanto: non modifica niente in Outlook.
#
# Lettore (modo normale): parte con Windows dalla cartella Esecuzione automatica (Plancia Outlook.vbs, creato
# da Plancia quando attivi il calendario di Outlook), cioe' nello stesso contesto del desktop e di Outlook.
# Tiene aperto Outlook classico in background (cosi' resta sincronizzato anche se usi il nuovo Outlook) e
# riscrive il file ogni 15 minuti, o subito quando Plancia lo chiede (file outlook_richiesta).
#   powershell -ExecutionPolicy Bypass -File outlook.ps1 -Ciclo -Out C:\plancia\data\outlook_calendario.json
#
# Una lettura sola (per provare):
#   powershell -ExecutionPolicy Bypass -File outlook.ps1 -Out $env:TEMP\ol.json
param(
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$DaysBack = 14,
    [int]$DaysAhead = 90,
    [switch]$Ciclo
)
$ErrorActionPreference = 'Stop'
$script:ol = $null

function Write-Json($path, $obj) {
    $json = $obj | ConvertTo-Json -Depth 4 -Compress
    $tmp = "$path.tmp"
    [IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding($false)))
    Move-Item -Force -LiteralPath $tmp -Destination $path
}

# chi sta girando: serve a capire gli errori COM (Plancia e Outlook con utenti o permessi diversi)
function Get-Diag {
    $d = [ordered]@{}
    try {
        $id = [Security.Principal.WindowsIdentity]::GetCurrent()
        $d.user = $id.Name
        $d.elevated = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
        $d.session = [Diagnostics.Process]::GetCurrentProcess().SessionId
        $d.outlook = @(Get-CimInstance Win32_Process -Filter "Name='OUTLOOK.EXE'" -ErrorAction SilentlyContinue | ForEach-Object {
            $owner = ''
            try { $o = Invoke-CimMethod -InputObject $_ -MethodName GetOwner -ErrorAction Stop; if ($o.User) { $owner = "$($o.Domain)\$($o.User)" } } catch { }
            [ordered]@{ session = $_.SessionId; owner = $owner }
        })
        $d.new_outlook = [bool](Get-Process -Name olk -ErrorAction SilentlyContinue)
        $d.reader = [bool]$Ciclo
    } catch { }
    return $d
}

function Text($v) {
    if ($null -eq $v) { return '' }
    return [string]$v
}

# da dove legge: profilo, casella, modo di connessione (serve a capire un calendario non aggiornato)
function Get-Source($ns, $cal) {
    $s = [ordered]@{}
    try { $s.profile = Text $ns.CurrentProfileName } catch { }
    try { $s.mode = [int]$ns.ExchangeConnectionMode } catch { }
    try { $s.offline = [bool]$ns.Offline } catch { }
    try { $s.store = Text $cal.Store.DisplayName } catch { }
    try { $s.store_file = Text $cal.Store.FilePath } catch { }
    try { $s.cached = [bool]$cal.Store.IsCachedExchange } catch { }
    try { $s.folder = Text $cal.FolderPath } catch { }
    try {
        $s.accounts = @(foreach ($acc in $ns.Accounts) { Text $acc.SmtpAddress })
    } catch { }
    return $s
}

# chiede a Outlook di sincronizzarsi con il server di posta (senza, aperto in background, puo' restare indietro)
function Request-Sync($ns) {
    try { $ns.SendAndReceive($false) } catch { }
    try {
        foreach ($so in $ns.SyncObjects) { try { $so.Start() } catch { } }
    } catch { }
}

function Get-Calendar([int]$back, [int]$ahead, [int]$syncWait = 0) {
    if ($null -eq $script:ol) {
        $script:ol = New-Object -ComObject Outlook.Application
        try { $script:ol.GetNamespace('MAPI').Logon('', '', $false, $false) } catch { }
    }
    $ns = $script:ol.GetNamespace('MAPI')
    $cal = $ns.GetDefaultFolder(9)   # 9 = calendario
    Request-Sync $ns
    if ($syncWait -gt 0) { Start-Sleep -Seconds $syncWait }
    $items = $cal.Items
    $items.Sort('[Start]')
    $items.IncludeRecurrences = $true
    $from = (Get-Date).Date.AddDays(-$back)
    $to = (Get-Date).Date.AddDays($ahead + 1)
    # il filtro di Outlook vuole le date nel formato breve del PC
    $filter = "[Start] < '" + $to.ToString('g') + "' AND [End] > '" + $from.ToString('g') + "'"
    $found = $items.Restrict($filter)
    $list = New-Object System.Collections.ArrayList
    $a = $found.GetFirst()
    while ($null -ne $a -and $list.Count -lt 3000) {
        try {
            $start = [datetime]$a.Start
            if ($start -ge $to) { break }
            $gid = ''
            try { $gid = Text $a.GlobalAppointmentID } catch { }
            if (-not $gid) { $gid = Text $a.EntryID }
            $body = ''
            try { $body = Text $a.Body } catch { }
            if ($body.Length -gt 3000) { $body = $body.Substring(0, 3000) }
            [void]$list.Add([ordered]@{
                id             = $gid
                subject        = Text $a.Subject
                start          = $start.ToString('yyyy-MM-ddTHH:mm')
                end            = ([datetime]$a.End).ToString('yyyy-MM-ddTHH:mm')
                all_day        = [bool]$a.AllDayEvent
                location       = Text $a.Location
                organizer      = Text $a.Organizer
                attendees      = Text $a.RequiredAttendees
                optional       = Text $a.OptionalAttendees
                categories     = Text $a.Categories
                busy           = [int]$a.BusyStatus
                recurring      = [bool]$a.IsRecurring
                meeting_status = [int]$a.MeetingStatus
                body           = $body
            })
        } catch { }
        $a = $found.GetNext()
    }
    return [ordered]@{
        ok          = $true
        from        = $from.ToString('yyyy-MM-dd')
        to          = $to.AddDays(-1).ToString('yyyy-MM-dd')
        exported_at = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
        reader      = [bool]$Ciclo
        source      = (Get-Source $ns $cal)
        items       = $list
    }
}

function Export-Once([int]$back, [int]$ahead, [int]$syncWait = 0) {
    try {
        Write-Json $Out (Get-Calendar $back $ahead $syncWait)
        return $true
    } catch {
        $msg = $_.Exception.Message
        $script:ol = $null   # Outlook chiuso o bloccato: al prossimo giro si riapre
        Write-Json $Out ([ordered]@{ ok = $false; error = $msg; diag = (Get-Diag); exported_at = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss'); items = @() })
        return $false
    }
}

if (-not $Ciclo) {
    if (Export-Once $DaysBack $DaysAhead 10) { exit 0 } else { exit 1 }
}

# --- lettore: un solo processo alla volta
$dir = Split-Path -Parent $Out
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$heartbeat = Join-Path $dir 'outlook_lettore.json'
$request = Join-Path $dir 'outlook_richiesta'
$stopFile = Join-Path $dir 'outlook_stop'
$configFile = Join-Path $dir 'outlook_config.json'
$mutex = New-Object Threading.Mutex($false, 'Local\PlanciaOutlookLettore')
if (-not $mutex.WaitOne(0)) { exit 0 }
$started = Get-Date
if (Test-Path $stopFile) { Remove-Item -Force $stopFile -ErrorAction SilentlyContinue }
$last = [datetime]::MinValue
$lastBeat = [datetime]::MinValue
$lastOk = $null
try {
    while ($true) {
        # Plancia chiede di fermarsi (calendario disattivato, aggiornamento, disinstallazione)
        if (Test-Path $stopFile) {
            if ((Get-Item $stopFile).LastWriteTime -gt $started) { Remove-Item -Force $stopFile -ErrorAction SilentlyContinue; break }
            Remove-Item -Force $stopFile -ErrorAction SilentlyContinue
        }
        $back = $DaysBack; $ahead = $DaysAhead; $minutes = 15
        if (Test-Path $configFile) {
            try {
                $cfg = Get-Content -Raw -Encoding UTF8 $configFile | ConvertFrom-Json
                if ($cfg.days_back) { $back = [int]$cfg.days_back }
                if ($cfg.days_ahead) { $ahead = [int]$cfg.days_ahead }
                if ($cfg.minutes) { $minutes = [int]$cfg.minutes }
            } catch { }
        }
        $asked = Test-Path $request
        if ($asked -or ((Get-Date) - $last).TotalMinutes -ge $minutes) {
            if ($asked) { Remove-Item -Force $request -ErrorAction SilentlyContinue }
            # su richiesta (Aggiorna adesso) aspetta che la sincronizzazione appena chiesta arrivi
            $wait = 3
            if ($asked) { $wait = 15 }
            if ($last -eq [datetime]::MinValue) { $wait = 30 }
            if (Export-Once $back $ahead $wait) { $lastOk = Get-Date }
            $last = Get-Date
        }
        if (((Get-Date) - $lastBeat).TotalSeconds -ge 30) {
            $beat = [ordered]@{ pid = $PID; at = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss'); started = $started.ToString('yyyy-MM-ddTHH:mm:ss') }
            if ($lastOk) { $beat.last_ok = $lastOk.ToString('yyyy-MM-ddTHH:mm:ss') }
            try { Write-Json $heartbeat $beat } catch { }
            $lastBeat = Get-Date
        }
        Start-Sleep -Seconds 3
    }
} finally {
    if (Test-Path $heartbeat) { Remove-Item -Force $heartbeat -ErrorAction SilentlyContinue }
    $mutex.ReleaseMutex()
}
