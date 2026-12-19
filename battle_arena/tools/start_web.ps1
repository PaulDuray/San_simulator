# -*- coding: utf-8 -*-
<#
.SYNOPSIS
    三国演武场一键启动器。

.DESCRIPTION
    1. 检查项目内 .venv 是否存在且可导入项目；
    2. 缺失时探测本机 Python 3.10+，询问后创建 .venv；
    3. 检查 data/ 与网页静态文件；
    4. 选择可用端口，启动 python -m battle_arena web 并打开浏览器。

.PARAMETER Port
    首选端口，默认 8000；被占用时自动向后尝试。

.PARAMETER NoBrowser
    不自动打开浏览器，仅启动后台。

.PARAMETER CheckOnly
    只做环境检查，不启动后台。
#>
[CmdletBinding()]
param(
    # 缺省不传 --port：Python 侧按项目实例端口段自动选择（主 8300~8500 / 克隆 8700~9000）
    [int]$Port = 0,
    [switch]$NoBrowser,
    [switch]$NoReload,
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Stop'
try {
    $Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [Console]::OutputEncoding = $Utf8NoBom
    $OutputEncoding = $Utf8NoBom
} catch {
    # 某些旧控制台不允许修改编码；不影响启动逻辑。
}
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $ProjectRoot '.venv'
$VenvPython = Join-Path $VenvDir 'Scripts\python.exe'
$MinimumVersion = [version]'3.10'
$DownloadUrl = 'https://www.python.org/downloads/windows/'

# v5.06b：本控制台的 CWD 不能停在项目目录——Windows 拒绝改名任何进程的
# CWD 目录，会卡死在线更新的换码改名。包解析改走 PYTHONPATH。
Set-Location -LiteralPath (Split-Path -Parent $ProjectRoot)
$env:PYTHONPATH = $ProjectRoot

function Write-Banner {
    Write-Host ''
    Write-Host '========================================' -ForegroundColor DarkYellow
    Write-Host '        三国演武场 · 一键启动' -ForegroundColor Yellow
    Write-Host '========================================' -ForegroundColor DarkYellow
    Write-Host ''
}

function Write-Step([string]$Message) {
    Write-Host "[检查] $Message" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "[正常] $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "[提示] $Message" -ForegroundColor Yellow
}

function Write-Err([string]$Message) {
    Write-Host "[错误] $Message" -ForegroundColor Red
}

function Read-YesNo {
    param(
        [Parameter(Mandatory = $true)][string]$Prompt,
        [bool]$Default = $true
    )
    $suffix = if ($Default) { '[Y/n]' } else { '[y/N]' }
    while ($true) {
        $answer = Read-Host "$Prompt $suffix"
        if ([string]::IsNullOrWhiteSpace($answer)) { return $Default }
        switch ($answer.Trim().ToLowerInvariant()) {
            'y' { return $true }
            'yes' { return $true }
            '是' { return $true }
            'n' { return $false }
            'no' { return $false }
            '否' { return $false }
            default { Write-Warn '请输入 y 或 n。' }
        }
    }
}

function Get-PythonVersion {
    param([Parameter(Mandatory = $true)][string]$Executable)
    try {
        if (-not (Test-Path -LiteralPath $Executable)) { return $null }
        $output = & $Executable --version 2>&1
        if ($LASTEXITCODE -ne 0) { return $null }
        $text = ($output | Out-String).Trim()
        if ($text -match 'Python\s+(\d+\.\d+(?:\.\d+)?)') {
            return [version]$matches[1]
        }
    } catch {
        return $null
    }
    return $null
}

function Get-PythonCandidates {
    $candidates = @()
    $seen = @{}

    function Add-Candidate {
        param([string]$Path)
        if ([string]::IsNullOrWhiteSpace($Path)) { return }
        if ($Path -match '\\WindowsApps\\') { return }
        try {
            $full = [System.IO.Path]::GetFullPath($Path)
        } catch {
            return
        }
        if ($seen.ContainsKey($full.ToLowerInvariant())) { return }
        $version = Get-PythonVersion -Executable $full
        if ($null -eq $version) { return }
        $seen[$full.ToLowerInvariant()] = $true
        $script:Candidates += [pscustomobject]@{
            Version = $version
            Path = $full
        }
    }

    $script:Candidates = @()
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($null -ne $py) {
        try {
            $listOutput = & $py.Source -0p 2>&1
            foreach ($line in ($listOutput | Out-String -Stream)) {
                if ($line -match '^\s*-V:(\d+\.\d+)(?:\[[^\]]+\])?\s+\*?\s+(.+?)\s*$') {
                    Add-Candidate $matches[2]
                }
            }
            $default = & $py.Source -c "import sys; print(sys.executable)" 2>&1
            if ($LASTEXITCODE -eq 0) {
                Add-Candidate (($default | Out-String).Trim())
            }
        } catch {
            Write-Warn "无法读取 py 启动器版本列表：$($_.Exception.Message)"
        }
    }

    foreach ($name in @('python.exe', 'python3.exe')) {
        $command = Get-Command $name -ErrorAction SilentlyContinue
        if ($null -ne $command) { Add-Candidate $command.Source }
    }

    $candidates = @($script:Candidates | Sort-Object Version -Descending)
    return $candidates
}
function Select-Python {
    $candidates = @(Get-PythonCandidates)
    $supported = @($candidates | Where-Object { $_.Version -ge $MinimumVersion })

    if ($supported.Count -eq 0) {
        Write-Err "未检测到 Python $MinimumVersion 或更高版本。"
        if ($candidates.Count -gt 0) {
            Write-Host '检测到的版本：'
            foreach ($item in $candidates) {
                Write-Host "  $($item.Version)  $($item.Path)"
            }
        }
        Write-Host ''
        Write-Host "请安装 Python $MinimumVersion+（建议 3.12/3.13/3.14）："
        Write-Host "  $DownloadUrl"
        Write-Host '安装时请勾选 “Add python.exe to PATH”。'
        if (Read-YesNo '是否现在打开 Python 下载页面？' $true) {
            try {
                Start-Process $DownloadUrl | Out-Null
            } catch {
                Write-Warn '无法自动打开浏览器，请手动访问上面的地址。'
            }
        }
        return $null
    }

    if ($supported.Count -eq 1) {
        $selected = $supported[0]
        Write-Ok "使用 Python $($selected.Version)：$($selected.Path)"
        return $selected
    }

    Write-Host ''
    Write-Host '检测到多个可用 Python：' -ForegroundColor Yellow
    for ($index = 0; $index -lt $supported.Count; $index++) {
        $item = $supported[$index]
        Write-Host ("  [{0}] Python {1}  {2}" -f ($index + 1), $item.Version, $item.Path)
    }
    Write-Host '  推荐选择版本最高的一项。'
    while ($true) {
        $answer = Read-Host "请选择用于创建 .venv 的 Python [1]"
        if ([string]::IsNullOrWhiteSpace($answer)) {
            return $supported[0]
        }
        $number = 0
        if ([int]::TryParse($answer.Trim(), [ref]$number) -and
            $number -ge 1 -and $number -le $supported.Count) {
            return $supported[$number - 1]
        }
        Write-Warn '请输入列表中的序号。'
    }
}

function Test-ProjectFiles {
    $required = @(
        'battle_arena\__main__.py',
        'battle_arena\web_data.py',
        'battle_arena\data_store.py',
        'battle_arena\web_server.py',
        'battle_arena\web\index.html',
        'battle_arena\web\styles.css',
        'battle_arena\web\app.js',
        'sgs_v2\__init__.py',
        'sgs_v2\battle_core\__init__.py',
        'data\generals.json',
        'data\general_config.json',
        'data\skills.json',
        'data\test_generals.json',
        'data\test_skills.json',
        'data\bonds.json',
        'data\meta.json',
        'data\normal_attack\troop_function_table_1_10000.csv'
    )
    # v5.07a：路径锚定 $ProjectRoot——v5.06c 把控制台 CWD 挪到仓库根（防
    # Windows 目录锁卡死在线更新的换码改名），相对路径从此不再指项目目录。
    $missing = @(
        $required | Where-Object { -not (Test-Path -LiteralPath (Join-Path $ProjectRoot $_)) }
    )
    if ($missing.Count -eq 0) {
        Write-Ok '项目文件与规范数据完整。'
        return $true
    }

    Write-Err '项目文件不完整，缺少：'
    foreach ($item in $missing) { Write-Host "  - $item" -ForegroundColor Red }

    if (($missing | Where-Object { $_ -like 'data\*' }).Count -gt 0) {
        Write-Err 'data/ 是正式武将/战法数据源，缺失时不会从 samples/ 自动重建；请恢复 data/ 后重试。'
        Write-Host '  旧版迁移可单独执行：python tools/normalize_data.py --force' -ForegroundColor Yellow
    }
    return $false
}

function Test-ProjectEnvironment {
    param([Parameter(Mandatory = $true)][string]$PythonExe)
    Write-Step '验证虚拟环境与项目导入……'
    $checkCode = @'
import sys
import battle_arena.web_server
print(sys.version.split()[0])
'@
    try {
        $output = & $PythonExe -c $checkCode 2>&1
        if ($LASTEXITCODE -ne 0) {
            Write-Err '虚拟环境无法导入 battle_arena.web_server：'
            Write-Host ($output | Out-String)
            return $false
        }
        $versionText = ($output | Out-String).Trim()
        Write-Ok "虚拟环境可用，Python $versionText。"
        return $true
    } catch {
        Write-Err "虚拟环境检查失败：$($_.Exception.Message)"
        return $false
    }
}

function Remove-BrokenVenv {
    if (-not (Test-Path -LiteralPath $VenvDir)) { return $true }
    if (-not (Read-YesNo '检测到 .venv 存在但不可用，是否删除并重建？' $true)) {
        Write-Warn '已取消；请手动删除 .venv 后重试。'
        return $false
    }
    try {
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
        Write-Ok '旧虚拟环境已删除。'
        return $true
    } catch {
        Write-Err "无法删除 .venv：$($_.Exception.Message)"
        return $false
    }
}

function Ensure-Venv {
    # v5.19：在线更新换码曾把项目内的 .venv 搬进 code_backup（整目录改名
    # 的历史遗留）——发现备份里有而项目里没有时自动搬回，不再要求重建。
    $rescuedVenv = Join-Path (Split-Path -Parent $ProjectRoot) 'code_backup\.venv'
    $rescuedPython = Join-Path $rescuedVenv 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $VenvPython) -and (Test-Path -LiteralPath $rescuedPython)) {
        Write-Step '检测到 .venv 被上次更新搬进了 code_backup，正在恢复……'
        try {
            Move-Item -LiteralPath $rescuedVenv -Destination $VenvDir
            Write-Ok '.venv 已恢复到项目目录。'
        } catch {
            Write-Warn "恢复 .venv 失败：$($_.Exception.Message)——将走正常创建流程。"
        }
    }

    if (Test-Path -LiteralPath $VenvPython) {
        $venvVersion = Get-PythonVersion -Executable $VenvPython
        if ($null -ne $venvVersion -and $venvVersion -ge $MinimumVersion) {
            Write-Ok "已发现项目虚拟环境：$VenvDir"
            if (Test-ProjectEnvironment -PythonExe $VenvPython) {
                return $true
            }
            Write-Err '现有 .venv 可以运行，但项目导入失败；请先修复代码/数据后重试。'
            return $false
        }
        Write-Warn "现有 .venv 的 Python 版本低于 $MinimumVersion 或无法识别。"
        if (-not (Remove-BrokenVenv)) { return $false }
    } elseif (Test-Path -LiteralPath $VenvDir) {
        Write-Warn '发现 .venv 目录，但其中没有 Scripts\python.exe。'
        if (-not (Remove-BrokenVenv)) { return $false }
    }

    Write-Step '未发现可用的项目虚拟环境 .venv。'
    $selected = Select-Python
    if ($null -eq $selected) {
        Write-Err "请先安装 Python $MinimumVersion+，然后重新运行本脚本。"
        return $false
    }

    Write-Host ''
    Write-Host "将使用 Python $($selected.Version) 创建虚拟环境：" -ForegroundColor Yellow
    Write-Host "  $VenvDir"
    Write-Host '虚拟环境只包含项目运行所需的隔离解释器，本项目不依赖第三方包。'
    if (-not (Read-YesNo '是否现在创建项目虚拟环境？' $true)) {
        Write-Warn '已取消创建；下次启动时会再次询问。'
        return $false
    }

    Write-Step '正在创建 .venv（首次可能需要几秒）……'
    try {
        & $selected.Path -m venv $VenvDir
    } catch {
        Write-Err "调用 Python 创建虚拟环境失败：$($_.Exception.Message)"
        return $false
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) {
        Write-Err '虚拟环境创建失败。'
        Write-Host '请确认该 Python 安装包含 venv / ensurepip 组件，或换一个 Python 版本重试。'
        return $false
    }

    $venvVersion = Get-PythonVersion -Executable $VenvPython
    if ($null -eq $venvVersion -or $venvVersion -lt $MinimumVersion) {
        Write-Err "虚拟环境 Python 版本不符合要求（需要 $MinimumVersion+）。"
        return $false
    }
    Write-Ok "虚拟环境创建成功：Python $venvVersion。"
    return (Test-ProjectEnvironment -PythonExe $VenvPython)
}

function Test-PortFree {    param([Parameter(Mandatory = $true)][int]$CandidatePort)
    if ($CandidatePort -le 0 -or $CandidatePort -gt 65535) { return $false }
    $listener = $null
    try {
        $listener = [System.Net.Sockets.TcpListener]::new(
            [System.Net.IPAddress]::Loopback,
            $CandidatePort
        )
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        if ($null -ne $listener) {
            try { $listener.Stop() } catch { }
        }
    }
}
# v5.06：Resolve-Port（+1..+20 试探与交互询问）已删——端口段选择移到
# web_server.resolve_port（主 8300~8500 / 克隆 8700~9000，按根目录名分段）。

function Start-BattleArenaWeb {
    $arguments = @(
        '-m', 'battle_arena', 'web',
        '--host', '127.0.0.1'
    )
    if ($Port -gt 0) { $arguments += @('--port', "$Port") }
    if (-not $NoReload) { $arguments += '--reload' }
    if (-not $NoBrowser) { $arguments += '--open' }

    Write-Host ''
    Write-Host '----------------------------------------' -ForegroundColor DarkYellow
    if ($Port -gt 0) {
        Write-Ok "后台启动：http://127.0.0.1:$Port/（显式端口）"
    } else {
        Write-Ok '后台启动中……端口按项目实例自动选择（主 8300~8500 / 克隆 8700~9000），以服务输出为准。'
    }
    if (-not $NoReload) {
        Write-Host '守护模式：后端代码更新时自动重启（-NoReload 可关闭）。'
    }
    if ($NoBrowser) {
        Write-Host '已使用 -NoBrowser，请手动打开上面的地址。'
    } else {
        Write-Host '浏览器将自动打开；关闭本窗口或按 Ctrl+C 可停止后台。'
    }
    Write-Host '----------------------------------------' -ForegroundColor DarkYellow
    Write-Host ''

    & $VenvPython @arguments
    $serverExit = $LASTEXITCODE
    if ($serverExit -ne 0) {
        Write-Err "后台已退出，退出码：$serverExit"
    } else {
        Write-Ok '后台已停止。'
    }
    return $serverExit
}

# ---------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------
Write-Banner
try {
    if (-not (Ensure-Venv)) { exit 1 }
    if (-not (Test-ProjectFiles)) { exit 1 }

    if ($CheckOnly) {
        Write-Host ''
        Write-Ok '环境检查通过。'
        Write-Host "虚拟环境 Python：$VenvPython"
        Write-Host "项目目录：$ProjectRoot"
        Write-Host '运行 start.bat 或去掉 -CheckOnly 即可启动后台。'
        exit 0
    }

    $exitCode = Start-BattleArenaWeb
    exit $exitCode
} catch {
    Write-Err "启动器异常：$($_.Exception.Message)"
    Write-Host $_.ScriptStackTrace -ForegroundColor DarkGray
    exit 1
}

