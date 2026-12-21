# Plancia - legge il calendario di Outlook classico (COM) e lo scrive in un file JSON per Plancia.
# Lo lancia il server di Plancia, senza finestre, ogni 15 minuti (se attivato in Impostazioni) o con "Aggiorna adesso".
# Legge soltanto: non modifica niente in Outlook.
#   powershell -ExecutionPolicy Bypass -File outlook.ps1 -Out data\outlook_calendario.json [-DaysBack 14] [-DaysAhead 90] [-Forza]
# Senza -Forza, se Outlook e' chiuso non lo apre e scrive solo "outlook_chiuso".
param(
    [Parameter(Mandatory = $true)][string]$Out,
    [int]$DaysBack = 14,
    [int]$DaysAhead = 90,
    [switch]$Forza
)
$ErrorActionPreference = 'Stop'

function Write-Result($obj) {
    $json = $obj | ConvertTo-Json -Depth 4 -Compress
    $tmp = "$Out.tmp"
    [IO.File]::WriteAllText($tmp, $json, (New-Object Text.UTF8Encoding($false)))
    Move-Item -Force -LiteralPath $tmp -Destination $Out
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
    } catch { }
    return $d
}

function Text($v) {
    if ($null -eq $v) { return '' }
    return [string]$v
}

try {
    if (-not $Forza -and -not (Get-Process -Name OUTLOOK -ErrorAction SilentlyContinue)) {
        Write-Result ([ordered]@{ ok = $false; error = 'outlook_chiuso'; items = @() })
        exit 0
    }
    $ol = New-Object -ComObject Outlook.Application
    $ns = $ol.GetNamespace('MAPI')
    $cal = $ns.GetDefaultFolder(9)   # 9 = calendario
    $items = $cal.Items
    $items.Sort('[Start]')
    $items.IncludeRecurrences = $true
    $from = (Get-Date).Date.AddDays(-$DaysBack)
    $to = (Get-Date).Date.AddDays($DaysAhead + 1)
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
    Write-Result ([ordered]@{
        ok          = $true
        from        = $from.ToString('yyyy-MM-dd')
        to          = $to.AddDays(-1).ToString('yyyy-MM-dd')
        exported_at = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
        items       = $list
    })
    exit 0
} catch {
    $msg = $_.Exception.Message
    Write-Result ([ordered]@{ ok = $false; error = $msg; diag = (Get-Diag); items = @() })
    exit 1
}
