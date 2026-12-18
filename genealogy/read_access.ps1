param(
    [Parameter(Mandatory)][string]$Source,
    [Parameter(Mandatory)][string]$Destination
)
$ErrorActionPreference = 'Stop'
$engine = New-Object -ComObject DAO.DBEngine.120
$db = $engine.OpenDatabase($Source, $false, $true)
try {
    if ($db.Updatable) { throw 'DAO did not open the file in read-only mode.' }
    $tables = [ordered]@{}
    foreach ($name in @('Last_Name', 'Family', 'Marriage')) {
        $rows = New-Object 'System.Collections.Generic.List[object]'
        $records = $db.OpenRecordset("SELECT * FROM [$name]", 4)
        try {
            while (-not $records.EOF) {
                $row = [ordered]@{}
                foreach ($field in $records.Fields) {
                    $value = $field.Value
                    if ($value -is [System.DBNull]) { $value = $null }
                    $row[$field.Name] = $value
                }
                $rows.Add($row)
                $records.MoveNext()
            }
        } finally {
            $records.Close()
        }
        if ($rows.Count -ne $db.TableDefs.Item($name).RecordCount) {
            throw "Incomplete table snapshot: $name"
        }
        $tables[$name] = $rows.ToArray()
    }
} finally {
    $db.Close()
}
$tables | ConvertTo-Json -Depth 5 -Compress | Set-Content -LiteralPath $Destination -Encoding UTF8
