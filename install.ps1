param(
    [switch]$Local,
    [switch]$Claude,
    [switch]$Gemini,
    [switch]$All,
    [string]$Target = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$SkillName = "icm-architect-plus"
$RepoUrl = "https://github.com/poVvisal/icm-architect-plus.git"
$ArchiveUrl = "https://github.com/poVvisal/icm-architect-plus/archive/refs/heads/main.zip"
$Payload = @("SKILL.md", "references", "assets", "scripts", "LICENSE", "README.md", "FORK.md")

$TmpDir = Join-Path ([System.IO.Path]::GetTempPath()) ("icm-install-" + [System.Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $TmpDir | Out-Null

function Install-SkillTo {
    param(
        [string]$SrcDir,
        [string]$Dest
    )
    if (Test-Path -LiteralPath $Dest) {
        if (-not $Force) {
            [Console]::Error.WriteLine("Already exists: $Dest")
            [Console]::Error.WriteLine("Re-run with -Force to update/overwrite.")
            return $false
        }
        Remove-Item -LiteralPath $Dest -Recurse -Force
    }

    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    foreach ($item in $Payload) {
        $src = Join-Path $SrcDir $item
        if (Test-Path -LiteralPath $src) {
            Copy-Item -LiteralPath $src -Destination (Join-Path $Dest $item) -Recurse -Force
        }
    }

    Get-ChildItem -LiteralPath $Dest -Directory -Recurse -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -LiteralPath $Dest -File -Recurse -Filter "*.pyc" -ErrorAction SilentlyContinue |
        Remove-Item -Force -ErrorAction SilentlyContinue

    Write-Host "Installed $SkillName -> $Dest"
    return $true
}

try {
    $SrcDir = ""
    if (Get-Command git -ErrorAction SilentlyContinue) {
        $RepoDir = Join-Path $TmpDir "repo"
        & git clone --depth 1 --quiet $RepoUrl $RepoDir
        if ($LASTEXITCODE -ne 0) {
            throw "git clone failed with exit code $LASTEXITCODE"
        }
        $SrcDir = $RepoDir
    } else {
        $ZipPath = Join-Path $TmpDir "main.zip"
        Invoke-WebRequest -Uri $ArchiveUrl -OutFile $ZipPath -UseBasicParsing
        Expand-Archive -Path $ZipPath -DestinationPath $TmpDir -Force
        $SrcDir = Join-Path $TmpDir "$SkillName-main"
    }

    $Dests = New-Object System.Collections.Generic.List[string]
    if ($Local) {
        $p1 = Join-Path (Get-Location).Path ".agents"
        $p2 = Join-Path $p1 "skills"
        $Dests.Add((Join-Path $p2 $SkillName))
    }
    if ($Claude) {
        $p1 = Join-Path $HOME ".claude"
        $p2 = Join-Path $p1 "skills"
        $Dests.Add((Join-Path $p2 $SkillName))
    }
    if ($Gemini) {
        $p1 = Join-Path $HOME ".gemini"
        $p2 = Join-Path $p1 "skills"
        $Dests.Add((Join-Path $p2 $SkillName))
    }
    if ($All) {
        $Matched = $false
        foreach ($d in @(".agents", ".claude", ".gemini", ".hermes", ".cursor")) {
            $base = Join-Path $HOME $d
            if (Test-Path -LiteralPath $base) {
                $skillsDir = Join-Path $base "skills"
                $Dests.Add((Join-Path $skillsDir $SkillName))
                $Matched = $true
            }
        }
        if (-not $Matched) {
            $p1 = Join-Path $HOME ".agents"
            $p2 = Join-Path $p1 "skills"
            $Dests.Add((Join-Path $p2 $SkillName))
        }
    }
    if ($Target) {
        $resolved = [System.IO.Path]::GetFullPath($Target)
        if ((Split-Path -Leaf $resolved) -eq $SkillName) {
            $Dests.Add($resolved)
        } else {
            $Dests.Add((Join-Path $resolved $SkillName))
        }
    }
    if ($Dests.Count -eq 0) {
        $p1 = Join-Path $HOME ".agents"
        $p2 = Join-Path $p1 "skills"
        $Dests.Add((Join-Path $p2 $SkillName))
    }

    $UniqueDests = $Dests | Select-Object -Unique
    $AllOk = $true
    foreach ($dest in $UniqueDests) {
        if (-not (Install-SkillTo -SrcDir $SrcDir -Dest $dest)) {
            $AllOk = $false
        }
    }
    if (-not $AllOk) {
        exit 1
    }
} finally {
    if (Test-Path -LiteralPath $TmpDir) {
        Remove-Item -LiteralPath $TmpDir -Recurse -Force -ErrorAction SilentlyContinue
    }
}
