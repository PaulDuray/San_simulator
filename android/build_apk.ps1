# 三战模拟器 APK 一键构建（v4.99 计划 §4）
# 前置：android/tools/ 下已就位 jdk/、gradle/、android-sdk/（首次由 install_env.ps1 安装）
# 产物：android/app/build/outputs/apk/release/app-release.apk

$ErrorActionPreference = 'Stop'
$Android = $PSScriptRoot
# 仓库根 = android/ 的上一级（battle_arena/ 与 android/ 同级）
$Repo = Split-Path -Parent $Android
$ArenaVenvPython = Join-Path $Repo 'battle_arena\.venv\Scripts\python.exe'

# ---------- 1. 定位 JDK ----------
$JdkHome = $null
$localJdk = Get-ChildItem -Directory (Join-Path $Android 'tools\jdk*') -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($localJdk) {
    $JdkHome = $localJdk.FullName
} elseif ($env:JAVA_HOME) {
    $JdkHome = $env:JAVA_HOME
}
if (-not $JdkHome -or -not (Test-Path (Join-Path $JdkHome 'bin\java.exe'))) {
    Write-Error "未找到 JDK 17。请先运行 install_env.ps1 安装构建环境。"
}
$env:JAVA_HOME = $JdkHome
$env:Path = "$JdkHome\bin;$env:Path"
Write-Host "[1/6] JDK: $JdkHome"

# ---------- 2. Android SDK ----------
$SdkDir = Join-Path $Android 'tools\android-sdk'
if (-not (Test-Path (Join-Path $SdkDir 'platforms\android-35'))) {
    Write-Error "SDK platform 35 缺失。请先运行 install_env.ps1。"
}
# properties 反斜杠会被当转义序列（\a 等坏路径）——一律写正斜杠
"sdk.dir=$($SdkDir -replace '\\', '/')" | Set-Content -Encoding ascii (Join-Path $Android 'local.properties')
Write-Host "[2/6] SDK: $SdkDir"

# ---------- 3. 图标与首发代码包 ----------
& $ArenaVenvPython -X utf8 (Join-Path $Android 'tools\icon_gen.py')
if ($LASTEXITCODE -ne 0) { Write-Error '图标生成失败' }
Write-Host '[3/6] 图标 OK'

$AssetsBootstrap = Join-Path $Android 'app\src\main\assets\bootstrap'
New-Item -ItemType Directory -Force $AssetsBootstrap | Out-Null
& $ArenaVenvPython -X utf8 (Join-Path $Android 'tools\make_zip.py') (Join-Path $AssetsBootstrap 'initial_code.zip')
if ($LASTEXITCODE -ne 0) { Write-Error '首发代码包生成失败' }
Write-Host '[4/6] 首发代码包 OK'

# ---------- 4. 签名 ----------
$Keystore = Join-Path $Android 'release.keystore'
$KeystoreProps = Join-Path $Android 'keystore.properties'
if (-not (Test-Path $Keystore)) {
    Write-Host '首次生成 release keystore（一次生成永久通用；丢失则无法覆盖安装）' -ForegroundColor Yellow
    $Password = -join ((33..90) + (97..122) | Get-Random -Count 24 | ForEach-Object { [char]$_ })
    & (Join-Path $JdkHome 'bin\keytool.exe') -genkeypair -v `
        -keystore $Keystore -alias sanarena -keyalg RSA -keysize 2048 `
        -validity 36500 -storepass $Password -keypass $Password `
        -dname 'CN=San Arena, O=sanarena'
    if ($LASTEXITCODE -ne 0) { Write-Error 'keystore 生成失败' }
    @"
storeFile=release.keystore
storePassword=$Password
keyAlias=sanarena
keyPassword=$Password
"@ | Set-Content -Encoding ascii $KeystoreProps
    Write-Host "keystore 已生成；密码保存在 keystore.properties（已 gitignore）。请自行备份这两个文件。"
}
Write-Host '[5/6] 签名就绪'

# ---------- 5. 构建 ----------
$Gradlew = Join-Path $Android 'gradlew.bat'
if (-not (Test-Path $Gradlew)) {
    $GradleBin = Get-ChildItem -Directory (Join-Path $Android 'tools\gradle*') |
        Select-Object -First 1
    if (-not $GradleBin) { Write-Error 'gradle 缺失。请先运行 install_env.ps1。' }
    Push-Location $Android
    & (Join-Path $GradleBin.FullName 'bin\gradle.bat') wrapper --gradle-version 8.10.2
    Pop-Location
}
Push-Location $Android
& $Gradlew assembleRelease --no-daemon
$Code = $LASTEXITCODE
Pop-Location
if ($Code -ne 0) { Write-Error 'gradle 构建失败（见上方日志）' }

$Apk = Join-Path $Android 'app\build\outputs\apk\release\app-release.apk'
Write-Host "[6/6] 构建完成：$Apk" -ForegroundColor Green
Write-Host "手机安装：adb install -r `"$Apk`"（或直接把 APK 传到手机点开安装，需允许未知来源）"
