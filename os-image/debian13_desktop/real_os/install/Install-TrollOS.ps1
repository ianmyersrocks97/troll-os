<#
Puts Troll OS on one external USB drive. Windows PowerShell 5.1, nothing else needed.

  Look only (changes nothing, no administrator needed):
    powershell -ExecutionPolicy Bypass -File Install-TrollOS.ps1 [-Image troll-os.raw]

  Write (erases that one drive, needs a PowerShell window opened as administrator):
    powershell -ExecutionPolicy Bypass -File Install-TrollOS.ps1 write -Image troll-os.raw -Sha256 <64 letters and digits> -Serial <serial number>

A drive is accepted only when it is connected by USB and holds no partition at all. There is no switch to skip a check.
#>
param(
    [Parameter(Position = 0)][ValidateSet('list', 'write')][string]$Mode = 'list',
    [string]$Image, [string]$Sha256, [string]$Serial
)
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'

if (-not ('TrollDisk' -as [type])) {
    Add-Type -TypeDefinition @'
using System; using System.IO; using System.Text; using System.ComponentModel; using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;
public static class TrollDisk {
    [DllImport("kernel32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern SafeFileHandle CreateFile(string name, uint access, uint share, IntPtr sec, uint how, uint flags, IntPtr t);
    public static FileStream Open(int number) {
        // Read and write, straight to the drive (write through).
        SafeFileHandle h = CreateFile(@"\\.\PhysicalDrive" + number, 0xC0000000, 3, IntPtr.Zero, 3, 0x80000000, IntPtr.Zero);
        if (h.IsInvalid) throw new Win32Exception(Marshal.GetLastWin32Error());
        return new FileStream(h, FileAccess.ReadWrite, 512);
    }
    public static uint Crc(byte[] d, int at, int n) {
        uint c = 0xFFFFFFFF;
        for (int i = at; i < at + n; i++) { c ^= d[i]; for (int k = 0; k < 8; k++) c = (c & 1) != 0 ? (c >> 1) ^ 0xEDB88320 : c >> 1; }
        return ~c;
    }
    static ulong U64(byte[] d, int at) { return BitConverter.ToUInt64(d, at); }
    static uint U32(byte[] d, int at) { return BitConverter.ToUInt32(d, at); }
    static void Put(byte[] d, int at, ulong v) { BitConverter.GetBytes(v).CopyTo(d, at); }
    static void Put(byte[] d, int at, uint v) { BitConverter.GetBytes(v).CopyTo(d, at); }
    const int H = 512, E = 1024, Rows = 128, Row = 128;
    public static bool Same(byte[] a, byte[] b, int n) {
        for (int i = 0; i < n; i++) if (a[i] != b[i]) return false;
        return true;
    }
    public static string NameOf(byte[] head, int row) {
        return Encoding.Unicode.GetString(head, E + row * Row + 56, 72).TrimEnd('\0');
    }
    public static void Check(byte[] d) {
        if (d.Length < 1 << 20 || d[510] != 0x55 || d[511] != 0xAA || Encoding.ASCII.GetString(d, H, 8) != "EFI PART"
            || U32(d, H + 12) != 92 || U64(d, H + 24) != 1 || U64(d, H + 72) != 2 || U32(d, H + 80) != Rows || U32(d, H + 84) != Row)
            throw new InvalidDataException("This file is not a Troll OS image.");
        byte[] h = new byte[92]; Array.Copy(d, H, h, 0, 92); Put(h, 16, 0u);
        if (Crc(h, 0, 92) != U32(d, H + 16) || Crc(d, E, Rows * Row) != U32(d, H + 88))
            throw new InvalidDataException("The list of partitions in this image is damaged.");
    }
    // Changes the first MiB in place: storage reaches the end of the drive, the backup list goes there too, and the drive
    // and its partitions get IDs of their own. Two Troll OS drives in one PC are told apart by them.
    // Returns the last 33 sectors of the drive.
    public static byte[] Grow(byte[] d, long driveBytes) {
        Check(d);
        if (driveBytes % 512 != 0) throw new InvalidDataException("odd drive size");
        ulong total = (ulong)driveBytes / 512, last = total - 34, far = 0; int state = -1;
        for (int i = 0; i < Rows; i++) {
            ulong end = U64(d, E + i * Row + 40);
            if (U64(d, E + i * Row) == 0 && U64(d, E + i * Row + 8) == 0) continue;
            if (end > far) far = end;
            Guid.NewGuid().ToByteArray().CopyTo(d, E + i * Row + 16);
            if (NameOf(d, i) == "HEXGENIE_STATE") { if (state >= 0) throw new InvalidDataException("two storage partitions"); state = i; }
        }
        if (state < 0 || U64(d, E + state * Row + 40) != far) throw new InvalidDataException("Storage is not the last partition in this image.");
        if (far > last) throw new InvalidDataException("The drive is too small for this image.");
        ulong grown = (last + 1) / 2048 * 2048 - 1;
        if (grown > far) Put(d, E + state * Row + 40, grown);
        Put(d, 446 + 12, (uint)Math.Min(total - 1, 0xFFFFFFFFUL));
        Put(d, H + 32, total - 1); Put(d, H + 48, last); Guid.NewGuid().ToByteArray().CopyTo(d, H + 56);
        Put(d, H + 88, Crc(d, E, Rows * Row));
        Put(d, H + 16, 0u); Put(d, H + 16, Crc(d, H, 92));
        byte[] tail = new byte[33 * 512];
        Array.Copy(d, E, tail, 0, Rows * Row); Array.Copy(d, H, tail, 32 * 512, 92);
        int b = 32 * 512;
        Put(tail, b + 24, total - 1); Put(tail, b + 32, 1UL); Put(tail, b + 72, total - 33);
        Put(tail, b + 16, 0u); Put(tail, b + 16, Crc(tail, b, 92));
        return tail;
    }
    // Null when the start of the drive shows no partition and no file system. Windows does not list every kind.
    public static string Leftover(byte[] d) {
        if (d.Length < 1 << 20) return "the start of the drive could not be read";
        string first = Encoding.ASCII.GetString(d, 0, 16);
        foreach (string s in new[] { "-FVE-FS-", "NTFS    ", "EXFAT   ", "MSDOS5.0", "mkfs.fat" })
            if (first.Substring(3, 8) == s) return "a file system (" + s.Trim() + ") without a partition";
        if (first.StartsWith("LUKS")) return "a locked Linux drive";
        if (d[1080] == 0x53 && d[1081] == 0xEF) return "a Linux file system without a partition";
        for (int i = 0; i < 4; i++) if (Encoding.ASCII.GetString(d, i * 512, 8) == "LABELONE") return "a Linux volume group";
        if (d[510] == 0x55 && d[511] == 0xAA)
            for (int i = 0; i < 4; i++) { byte t = d[446 + 16 * i + 4]; if (t != 0 && t != 0xEE) return "a partition that Windows did not list"; }
        if (Encoding.ASCII.GetString(d, H, 8) == "EFI PART")
            for (int i = E; i < E + Rows * Row; i += Row) if (U64(d, i) != 0 || U64(d, i + 8) != 0) return "a partition that Windows did not list";
        return null;
    }
}
'@
}

function Get-DriveFacts {
    # Reads what Windows already knows. Opens no drive and changes nothing.
    $shell = New-Object -ComObject Shell.Application
    foreach ($d in @(Get-Disk | Sort-Object Number)) {
        $parts = @(); $readable = $true
        try {
            foreach ($p in @(Get-Partition -ErrorAction Stop | Where-Object { $_.DiskNumber -eq $d.Number })) {
                $letter = "$($p.DriveLetter)".Trim([char]0, ' ')
                $row = [ordered]@{ Type = "$($p.GptType)$($p.MbrType)"; Size = [long]$p.Size; Letter = $letter; FileSystem = ''
                    Windows = $false; BitLocker = $false; Files = $null }
                if ($letter) {
                    try { $row.FileSystem = "$((Get-Volume -DriveLetter $letter -ErrorAction Stop).FileSystem)" } catch { }
                    try {
                        $lock = $shell.NameSpace("${letter}:\").Self.ExtendedProperty('System.Volume.BitLockerProtection')
                        $row.BitLocker = ($null -ne $lock) -and (@(0, 2) -notcontains [int]$lock)
                    } catch { }
                    $row.Windows = [IO.File]::Exists("${letter}:\Windows\System32\ntoskrnl.exe")
                    try {
                        $row.Files = @([IO.Directory]::GetFileSystemEntries("${letter}:\") | Where-Object {
                            @('System Volume Information', '$RECYCLE.BIN') -notcontains [IO.Path]::GetFileName($_) }).Count
                    } catch { }
                }
                $parts += [pscustomobject]$row
            }
        } catch { $readable = $false }
        [pscustomobject]@{ Number = [int]$d.Number; Name = "$($d.FriendlyName)".Trim(); Serial = "$($d.SerialNumber)".Trim()
            Size = [long]$d.Size; Bus = "$($d.BusType)"; Sector = [int]$d.LogicalSectorSize; UniqueId = "$($d.UniqueId)"; Path = "$($d.Path)"
            IsBoot = [bool]$d.IsBoot; IsSystem = [bool]$d.IsSystem; IsOffline = [bool]$d.IsOffline; IsReadOnly = [bool]$d.IsReadOnly
            Readable = $readable; PartitionCount = [int]$d.NumberOfPartitions; Partitions = $parts }
    }
}

$Kinds = @{
    '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' = 'EFI', 'It has an EFI system partition, so a computer may start from it.'
    '239'                                    = 'EFI', 'It has an EFI system partition, so a computer may start from it.'
    '{e3c9e316-0b5c-4db8-817d-f92df00215ae}' = 'RESERVED', 'It has a Microsoft Reserved partition.'
    '{de94bba4-06d1-4d40-a16a-bfd50179d6ac}' = 'RECOVERY', 'It has a Windows recovery partition.'
    '39'                                     = 'RECOVERY', 'It has a Windows recovery partition.'
}

function Get-Refusals($Drive, $All, [long]$Need) {
    # Every reason not to use this drive, as a code, a bar and plain words. No reasons means it may be used.
    $parts = @($Drive.Partitions)
    if ($Drive.IsBoot -or $Drive.IsSystem) { 'BOOT|This PC starts from this drive.' }
    if ($Drive.Bus -cne 'USB') { "NOT_USB|It is not connected by USB (Windows says: $($Drive.Bus)). Only an external USB drive can be used." }
    if ($Drive.Serial -match '^(.)\1*$' -or -not $Drive.Serial) { 'NO_SERIAL|It has no usable serial number, so it cannot be told apart from other drives.' }
    elseif (@($All | Where-Object { $_.Serial -eq $Drive.Serial }).Count -ne 1) { 'SAME_SERIAL|Another connected drive reports the same serial number. Unplug the other one and look again.' }
    if ($Drive.Sector -ne 512) { "SECTOR|It uses $($Drive.Sector)-byte sectors. This image needs 512." }
    if ($Drive.Size -lt $Need) { "SMALL|It is too small. It needs at least $(Show-Size $Need)." }
    if ($Drive.IsOffline -or $Drive.IsReadOnly) { 'OFF|Windows has it switched off or write-protected.' }
    if (-not $Drive.Readable) { 'UNREADABLE|Windows could not list its partitions.' }
    if (@($parts | Where-Object { $_.Windows }).Count) { 'WINDOWS|Windows is installed on it.' }
    if (@($parts | Where-Object { $_.BitLocker }).Count) { 'BITLOCKER|It is protected by BitLocker.' }
    $parts | ForEach-Object { $Kinds[$_.Type.ToLowerInvariant()] } | Where-Object { $_ } | ForEach-Object -Begin { $k = @() } -Process { $k += $_ } -End {
        for ($i = 0; $i -lt $k.Count; $i += 2) { "$($k[$i])|$($k[$i + 1])" } } | Select-Object -Unique
    foreach ($p in $parts) {
        if ($p.Letter -and $null -eq $p.Files) { "LOCKED|Volume $($p.Letter): could not be opened. It may be locked." }
        elseif ($p.Files) { "FILES|Volume $($p.Letter): holds $($p.Files) files or folders." }
    }
    $count = [Math]::Max($parts.Count, $Drive.PartitionCount)
    if ($count) { "PARTITIONS|It is not empty: it has $count partition(s)." }
}

function Get-Advice($Drive, $Refusals) {
    # What to do about a drive that is only refused because it is not empty.
    $codes = @($Refusals | ForEach-Object { $_.Split('|')[0] } | Select-Object -Unique)
    if (-not $codes.Count) { return }
    $types = @($Drive.Partitions | ForEach-Object { $_.Type.ToLowerInvariant() } | Sort-Object) -join ' '
    $troll = $types -eq (@('{0fc63daf-8483-4772-8e79-3d69d8477de4}') * 4 + '{21686148-6449-6e6f-744e-656564454649}' + '{c12a7328-f81f-11d2-ba4b-00a0c93ec93b}' -join ' ')
    $fixable = @('FILES', 'PARTITIONS', 'RESERVED'); if ($troll) { $fixable += 'EFI' }
    if (@($codes | Where-Object { $fixable -notcontains $_ }).Count) { return 'Leave this drive alone.' }
    $volumes = @($Drive.Partitions | Where-Object { $_.Type -ne '{e3c9e316-0b5c-4db8-817d-f92df00215ae}' })
    if (-not $troll -and ($volumes.Count -or -not @($Drive.Partitions).Count)) {
        'New drives usually come with one volume, sometimes with setup files from the maker. If this is the new drive:'
        '1. Open it in File Explorer and copy away anything you want to keep.'
        '2. Right-click Start, choose Disk Management, and find the drive with this name and size.'
        '3. Right-click its volume, choose Delete Volume, read the warning and agree. Repeat until all of it says Unallocated.'
        '   That erases the drive. If you see a C: volume there, stop: it is the wrong drive.'
        '4. Run this list again.'
    } else {
        if ($troll) { 'It looks like Troll OS is already on this drive. Installing again ERASES every file saved there. To clear it anyway:' }
        else { 'Only an empty area reserved by Windows is left, which Disk Management does not show. To clear it:' }
        '1. Right-click Start and choose Terminal (Admin).'
        "2. Paste this line, read the question Windows asks, and answer Y:"
        "   Get-Disk | Where-Object { `$_.BusType -eq 'USB' -and `"`$(`$_.SerialNumber)`".Trim() -eq '$($Drive.Serial.Replace("'", "''"))' } | Clear-Disk -RemoveData"
        '3. Run this list again.'
    }
}

function Show-Size([long]$Bytes) { '{0:N0} GB' -f ($Bytes / 1e9) }

function Show-Drives([long]$Need) {
    $all = @(Get-DriveFacts)
    foreach ($d in $all) {
        ''
        "$($d.Name)"
        "  Serial number:  $(if ($d.Serial) { $d.Serial } else { '(none)' })"
        "  Size:           $(Show-Size $d.Size)"
        "  Connected by:   $($d.Bus)"
        $no = @(Get-Refusals $d $all $Need)
        if ($no.Count) {
            '  REFUSED'
            $no | ForEach-Object { "   - $($_.Split('|', 2)[1])" }
            @(Get-Advice $d $no) | ForEach-Object { "     $_" }
        } else { '  ALLOWED. Writing would erase it. Check the name, size and serial number against the drive in your hand.' }
    }
    ''
    if (-not $Need) { 'The size was not checked. Add -Image <file> to check it.' }
    'Nothing was written.'
}

function Get-Identity($d) { (@($d.Number, $d.Name, $d.Serial, $d.Size, $d.Bus, $d.UniqueId, $d.Path) -join '|') }

function Select-Drive([string]$Serial, [long]$Need, $Expected) {
    # The one drive with exactly this serial number, judged from fresh facts. Throws on any doubt.
    $all = @(Get-DriveFacts)
    $hit = @($all | Where-Object { $_.Serial -ceq $Serial })
    if (-not $Serial -or -not $hit.Count) { throw 'No connected drive has exactly that serial number. Nothing was written.' }
    foreach ($d in $hit) {
        $no = @(Get-Refusals $d $all $Need)
        if ($no.Count) { throw "This drive is refused: $(($no | ForEach-Object { $_.Split('|', 2)[1] }) -join ' ') Nothing was written." }
    }
    if ($Expected -and (Get-Identity $hit[0]) -cne (Get-Identity $Expected)) { throw 'The drive changed while it was being checked. Nothing was written.' }
    $hit[0]
}

function Open-Drive([int]$Number) { [TrollDisk]::Open($Number) }

function Read-Full($Stream, [byte[]]$Buffer, [int]$Count) {
    $got = 0
    while ($got -lt $Count) {
        $n = $Stream.Read($Buffer, $got, $Count - $got)
        if ($n -le 0) { throw 'Reading stopped too early.' }
        $got += $n
    }
}

function Invoke-Pass($From, [long]$Length, $Hash, $To, [string]$What) {
    # Reads from the current place to Length, adding to the hash and copying to $To when given.
    $buffer = New-Object byte[] (4MB)
    $at = $From.Position; $next = $at
    while ($at -lt $Length) {
        $n = [int][Math]::Min($buffer.Length, $Length - $at)
        Read-Full $From $buffer $n
        [void]$Hash.TransformBlock($buffer, 0, $n, $buffer, 0)
        if ($To) { $To.Write($buffer, 0, $n) }
        $at += $n
        if ($at -ge $next) { Write-Progress -Activity $What -Status "$(Show-Size $at) of $(Show-Size $Length)" -PercentComplete (100 * $at / $Length); $next += 1GB }
    }
    Write-Progress -Activity $What -Completed
}

function Complete-Hash($Hash) { [void]$Hash.TransformFinalBlock((New-Object byte[] 0), 0, 0); [BitConverter]::ToString($Hash.Hash).Replace('-', '').ToLowerInvariant() }

function Test-Written($Drive, [long]$At, [byte[]]$Want) {
    # Drives only read whole sectors, and every piece here is whole sectors.
    $got = New-Object byte[] $Want.Length
    [void]$Drive.Seek($At, 'Begin'); Read-Full $Drive $got $got.Length
    if (-not [TrollDisk]::Same($got, $Want, $Want.Length)) { throw 'What was read back is different. Do not use this drive.' }
}

function Write-Image($Source, $Drive, [long]$DriveSize, [string]$Sha256) {
    # The start of the drive is written last. Until everything else has been read back and matches, the drive stays
    # empty to Windows and to the PC, so an interrupted write can simply be run again.
    $first = 1MB
    $head = New-Object byte[] $first
    [void]$Source.Seek(0, 'Begin'); Read-Full $Source $head $first
    $new = [byte[]]$head.Clone()
    $tail = [TrollDisk]::Grow($new, $DriveSize)
    [void]$Drive.Seek(0, 'Begin'); $Drive.Write((New-Object byte[] $first), 0, $first)
    $copy = New-Object Security.Cryptography.SHA256Cng
    Invoke-Pass $Source $Source.Length $copy $Drive 'Writing Troll OS'
    $Drive.Flush()
    $check = New-Object Security.Cryptography.SHA256Cng
    [void]$check.TransformBlock($head, 0, $first, $head, 0)
    [void]$Drive.Seek($first, 'Begin')
    Invoke-Pass $Drive $Source.Length $check $null 'Reading it back to check'
    if ((Complete-Hash $check) -cne $Sha256) { throw 'What was read back does not match the image. The drive was left empty. Try another cable or port.' }
    [void]$Drive.Seek($DriveSize - $tail.Length, 'Begin'); $Drive.Write($tail, 0, $tail.Length); $Drive.Flush()
    Test-Written $Drive ($DriveSize - $tail.Length) $tail
    [void]$Drive.Seek(0, 'Begin'); $Drive.Write($new, 0, $first); $Drive.Flush()
    Test-Written $Drive 0 $new
}

function Invoke-TrollWrite([string]$Image, [string]$Sha256, [string]$Serial) {
    if ($Sha256 -notmatch '^[0-9a-fA-F]{64}$') { throw 'Give the SHA-256 of the image: 64 letters and digits. Nothing was written.' }
    $Sha256 = $Sha256.ToLowerInvariant()
    $source = New-Object IO.FileStream($Image, 'Open', 'Read', 'Read', 512)
    try {
        if ($source.Length % 512 -or $source.Length -lt 2MB) { throw 'This file is not a Troll OS image. Nothing was written.' }
        $chosen = Select-Drive $Serial $source.Length $null
        $head = New-Object byte[] (1MB)
        Read-Full $source $head $head.Length
        [TrollDisk]::Check($head)
        if ([TrollDisk]::NameOf($head, 0) -ceq 'TROLL_TEST_ONLY') { throw 'This is a test image with a test account. Nothing was written.' }
        'Checking the image. This takes a few minutes.'
        [void]$source.Seek(0, 'Begin')
        $hash = New-Object Security.Cryptography.SHA256Cng
        Invoke-Pass $source $source.Length $hash $null 'Checking the image'
        if ((Complete-Hash $hash) -cne $Sha256) { throw 'The image does not match that SHA-256. Nothing was written.' }
        $chosen = Select-Drive $Serial $source.Length $chosen
        $drive = Open-Drive $chosen.Number
        try {
            # While it is held open, Windows cannot give this drive's number to another one. So look once more now.
            $chosen = Select-Drive $Serial $source.Length $chosen
            [void]$drive.Seek(0, 'Begin'); Read-Full $drive $head $head.Length
            $left = [TrollDisk]::Leftover($head)
            if ($left) { throw "This drive is not empty: it has $left. Nothing was written." }
            "Writing to $($chosen.Name), $(Show-Size $chosen.Size), serial number $($chosen.Serial). Keep the PC on and the drive plugged in."
            Write-Image $source $drive $chosen.Size $Sha256
        } finally { $drive.Dispose() }
    } finally { $source.Dispose() }
    'Done. Everything was read back and matches.'
    'If Windows offers to format the drive, choose Cancel. Use Safely Remove Hardware before you unplug it.'
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        if ($Image) { $Image = (Resolve-Path -LiteralPath $Image).ProviderPath }
        if ($Mode -eq 'list') {
            Show-Drives $(if ($Image) { (Get-Item -LiteralPath $Image).Length } else { 0 })
            exit 0
        }
        $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
        if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw 'Writing needs a window opened as administrator. Right-click Start, choose Terminal (Admin), and run the same line there. Nothing was written.'
        }
        if (-not $Image -or -not $Sha256 -or -not $Serial) { throw 'Writing needs -Image, -Sha256 and -Serial. Nothing was written.' }
        Invoke-TrollWrite $Image $Sha256 $Serial
        exit 0
    } catch {
        "STOPPED: $($_.Exception.Message)"
        exit 1
    }
}
