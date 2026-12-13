# 首次安装构建环境（v4.99 计划 §4；只装 PC，约 750 MB）
# 前置：android/tools/downloads/ 下已有 jdk17.zip / gradle.zip / cmdline-tools.zip

$ErrorActionPreference = 'Stop'
$Android = $PSScriptRoot
$Dl = Join-Path $Android 'tools\downloads'
$Tools = Join-Path $Android 'tools'

# ---------- 1. JDK ----------
if (-not (Get-ChildItem -Directory (Join-Path $Tools 'jdk*') -ErrorAction SilentlyContinue)) {
    Write-Host '解压 JDK 17 ……'
    Expand-Archive -Force (Join-Path $Dl 'jdk17.zip') $Dl
    $top = Get-ChildItem -Directory $Dl | Where-Object Name -like 'jdk-*' | Select-Object -First 1
    Move-Item $top.FullName (Join-Path $Tools 'jdk17')
}

# ---------- 2. Gradle ----------
if (-not (Get-ChildItem -Directory (Join-Path $Tools 'gradle*') -ErrorAction SilentlyContinue)) {
    Write-Host '解压 Gradle ……'
    Expand-Archive -Force (Join-Path $Dl 'gradle.zip') $Dl
    $top = Get-ChildItem -Directory $Dl | Where-Object Name -like 'gradle-*' | Select-Object -First 1
    Move-Item $top.FullName (Join-Path $Tools 'gradle-8.10.2')
}

# ---------- 3. Android SDK ----------
$Sdk = Join-Path $Tools 'android-sdk'
if (-not (Test-Path (Join-Path $Sdk 'platforms\android-35'))) {
    Write-Host '安装 Android SDK 组件（platform-tools / platform 35 / build-tools 35）……'
    $CmdlineTools = Join-Path $Sdk 'cmdline-tools'
    New-Item -ItemType Directory -Force (Join-Path $CmdlineTools 'latest') | Out-Null
    $Tmp = Join-Path $Dl 'cmdline-tools-extract'
    if (Test-Path $Tmp) { Remove-Item -Recurse -Force $Tmp }
    Expand-Archive -Force (Join-Path $Dl 'cmdline-tools.zip') $Tmp
    $inner = Get-ChildItem -Directory $Tmp | Select-Object -First 1
    Copy-Item -Recurse -Force (Join-Path $inner.FullName '*') (Join-Path $CmdlineTools 'latest')

    $env:JAVA_HOME = (Get-ChildItem -Directory (Join-Path $Tools 'jdk*') | Select-Object -First 1).FullName
    $env:Path = "$env:JAVA_HOME\bin;$env:Path"
    $SdkManager = Join-Path $CmdlineTools 'latest\bin\sdkmanager.bat'
    cmd /c "`"$SdkManager`" --sdk_root=`"$Sdk`" --licenses" 2>&1 |
        ForEach-Object { $_; if ($_ -match 'license') { 'y' } } | Out-Null
    # licenses 交互在部分环境不稳定，改用 yes 管道重试
    cmd /c "echo y | `"$SdkManager`" --sdk_root=`"$Sdk`" --licenses" | Out-Null
    cmd /c "`"$SdkManager`" --sdk_root=`"$Sdk`" `"platform-tools`" `"platforms;android-35`" `"build-tools;35.0.0`""
    if ($LASTEXITCODE -ne 0) { Write-Error 'SDK 组件安装失败' }
}

Write-Host '构建环境就绪。运行 build_apk.ps1 构建 APK。' -ForegroundColor Green
