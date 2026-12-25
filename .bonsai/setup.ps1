$ErrorActionPreference = "Stop"
$version = "2.9.3"
$archiveHash = "99dade2e7e91dff99c2016c94d050578383177a7815dc5e655dbd79984f351c0"

Push-Location $PSScriptRoot
try {
    if (!(Test-Path "./Bonsai.exe") -or
        (Get-Item "./Bonsai.exe").VersionInfo.ProductVersion -notlike "$version*") {
        $tempDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ([System.Guid]::NewGuid().ToString())
        New-Item -ItemType Directory -Path $tempDirectory | Out-Null
        try {
            $archive = Join-Path $tempDirectory "Bonsai.zip"
            Invoke-WebRequest "https://github.com/bonsai-rx/bonsai/releases/download/$version/Bonsai.zip" -OutFile $archive
            if ((Get-FileHash $archive -Algorithm SHA256).Hash -ne $archiveHash) {
                throw "Bonsai archive checksum does not match the pinned release."
            }
            Expand-Archive $archive -DestinationPath $tempDirectory -Force
            Copy-Item (Join-Path $tempDirectory "Bonsai.exe") "./Bonsai.exe" -Force
        }
        finally {
            Remove-Item $tempDirectory -Recurse -Force
        }
    }
    # Bonsai.exe is a GUI program: PowerShell would not wait for it with "&", so wait explicitly
    # until the package installation has finished and check its exit code.
    Write-Host "Installing/restoring Bonsai packages (this can take several minutes the first time)..."
    $bonsai = Start-Process -FilePath ".\Bonsai.exe" -ArgumentList "--no-editor" -Wait -PassThru
    if ($bonsai.ExitCode -ne 0) {
        throw "Bonsai package restore failed (exit code $($bonsai.ExitCode))."
    }
    Write-Host "Bonsai is ready."
}
finally {
    Pop-Location
}