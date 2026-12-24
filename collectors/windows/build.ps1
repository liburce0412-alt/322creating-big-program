param([switch]$Test, [switch]$TestClient, [string]$TestServer, [switch]$Package, [switch]$CaptureClient)
$ErrorActionPreference = 'Stop'
if ($TestClient -and -not $TestServer) { throw '客户端验收需要隔离测试服务地址（-TestServer）。' }
$compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
}
$out = Join-Path $PSScriptRoot 'build'
[IO.Directory]::CreateDirectory($out) | Out-Null
$out = (Resolve-Path -LiteralPath $out).ProviderPath
$sdkVersion = '1.0.3351.48'
$packageName = 'microsoft.web.webview2'
$sdkHash = 'ad98e9d951361e62b6edc137273ec1787242c5c28539c1a101f98a1e07d060f9'
$sdkRoot = Join-Path $out 'webview2-sdk'
$sdk = Join-Path $sdkRoot $sdkVersion
$nugetRoot = if ($env:NUGET_PACKAGES) { $env:NUGET_PACKAGES } else { Join-Path $env:USERPROFILE '.nuget/packages' }
$sharedSdk = Join-Path $nugetRoot "$packageName/$sdkVersion"
if (Test-Path -LiteralPath (Join-Path $sharedSdk 'lib/net462/Microsoft.Web.WebView2.WinForms.dll')) { $sdk = $sharedSdk }
if (-not (Test-Path -LiteralPath (Join-Path $sdk 'lib/net462/Microsoft.Web.WebView2.WinForms.dll'))) {
    [IO.Directory]::CreateDirectory($sdkRoot) | Out-Null
    $file = "$packageName.$sdkVersion.nupkg"
    $archive = Join-Path $sdkRoot $file
    if (-not (Test-Path -LiteralPath $archive)) {
        $url = "https://api.nuget.org/v3-flatcontainer/$packageName/$sdkVersion/$file"
        $download = Join-Path $sdkRoot ('download-' + [guid]::NewGuid().ToString('N'))
        try {
            try { Invoke-WebRequest -Uri $url -OutFile $download -TimeoutSec 90 }
            catch {
                $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
                if ($null -eq $launcher) { throw }
                $fetch = @'
from urllib.request import urlopen
import shutil
import sys

with urlopen(sys.argv[1], timeout=90) as response, open(sys.argv[2], 'wb') as output:
    shutil.copyfileobj(response, output)
'@
                & $launcher.Source -3.13 -c $fetch $url $download
                if ($LASTEXITCODE -ne 0) { throw '无法从 NuGet 下载 WebView2 SDK。' }
            }
            if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ine $sdkHash) {
                throw 'WebView2 SDK 文件校验失败。'
            }
            Move-Item -LiteralPath $download -Destination $archive
        } finally {
            if (Test-Path -LiteralPath $download) { Remove-Item -LiteralPath $download }
        }
    } elseif ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ine $sdkHash) {
        throw 'WebView2 SDK 文件校验失败。'
    }
    $sdkArchive = [IO.Compression.ZipFile]::OpenRead($archive)
    try {
        foreach ($entry in $sdkArchive.Entries) {
            if ($entry.FullName -match '^(lib/net462/Microsoft\.Web\.WebView2\.(WinForms|Core)\.dll|runtimes/win-(x64|x86)/native/WebView2Loader\.dll|LICENSE\.txt)$') {
                $dest = Join-Path $sdk $entry.FullName
                [IO.Directory]::CreateDirectory((Split-Path -Parent $dest)) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $dest, $true)
            }
        }
    } finally { $sdkArchive.Dispose() }
}

$arch = if ($compiler -match 'Framework64') { 'x64' } else { 'x86' }
$core = Join-Path $sdk 'lib/net462/Microsoft.Web.WebView2.Core.dll'
$winforms = Join-Path $sdk 'lib/net462/Microsoft.Web.WebView2.WinForms.dll'
$loader = Join-Path $sdk "runtimes/win-$arch/native/WebView2Loader.dll"
$licence = Join-Path $out 'WebView2-LICENSE.txt'
Copy-Item -LiteralPath $core, $winforms, $loader -Destination $out -Force
Copy-Item -LiteralPath (Join-Path $sdk 'LICENSE.txt') -Destination $licence -Force

$program = Join-Path $out 'CampusAI.exe'
$sources = Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' -File
$wpf = Join-Path (Split-Path -Parent $compiler) 'WPF'
$options = @('/nologo', '/codepage:65001', '/optimize+', "/platform:$arch", "/lib:$wpf",
    '/reference:UIAutomationClient.dll', '/reference:UIAutomationTypes.dll', '/reference:WindowsBase.dll',
    '/reference:System.Windows.Forms.dll', '/reference:System.Drawing.dll', '/reference:System.Net.Http.dll',
    '/reference:System.Security.dll', '/reference:System.Web.Extensions.dll',
    "/reference:$core", "/reference:$winforms")
$scene = Join-Path $PSScriptRoot 'pearl-scene.jpg'
$options += "/resource:$scene,CampusActivity.PearlScene"
$icon = Join-Path $PSScriptRoot 'CampusAI.ico'
$options += "/win32icon:$icon"
& $compiler @options /target:winexe "/out:$program" $sources.FullName
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$frontend = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../../frontend')).ProviderPath
$pages = 'client.html','login.html','register.html','activity.html','ai-report.html','achievements.html',
    'dashboard.html','records.html','stats.html','pomodoro.html','admin.html','stats.js'
$ui = Join-Path $out 'ui'
$nextUi = Join-Path $out ('ui-stage-' + [guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($nextUi) | Out-Null
function Remove-BuiltUi([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) { return }
    $resolved = (Resolve-Path -LiteralPath $Path).ProviderPath
    if ((Split-Path -LiteralPath $resolved) -ine $out -or $resolved -ine $Path -or
        ((Get-Item -LiteralPath $resolved -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        @(Get-ChildItem -LiteralPath $resolved -Recurse -Force -Attributes ReparsePoint).Count -ne 0) {
        throw 'Windows 界面构建目录超出范围。'
    }
    Remove-Item -LiteralPath $resolved -Recurse -Force
}
try {
    foreach ($page in $pages) { Copy-Item -LiteralPath (Join-Path $frontend $page) -Destination $nextUi }
    foreach ($dir in 'js','css','activity','assets') {
        $dest = Join-Path $nextUi $dir
        [IO.Directory]::CreateDirectory($dest) | Out-Null
        $runtimeExtensions = if ($dir -eq 'assets') { '.webp','.png','.jpg','.svg','.ico','.frag','.txt','.woff','.woff2' }
            else { '.js','.css','.txt' }
        foreach ($file in Get-ChildItem -LiteralPath (Join-Path $frontend $dir) -File) {
            if ($file.Extension -in $runtimeExtensions) { Copy-Item -LiteralPath $file.FullName -Destination $dest }
        }
    }
    Remove-BuiltUi $ui
    Move-Item -LiteralPath $nextUi -Destination $ui
} finally {
    Remove-BuiltUi $nextUi
}
Write-Output $program
function Run-Test([string]$Name) {
    $testBinary = Join-Path $out ("campus-test-" + [guid]::NewGuid() + ".exe")
    try {
        $testSources = @(Join-Path $PSScriptRoot "tests/$Name.cs")
        if ($Name -eq 'ClientTests') { $testSources += Join-Path $PSScriptRoot 'tests/HybridRecordTests.cs' }
        & $compiler @options /target:exe "/main:CampusActivity.$Name" "/out:$testBinary" $sources.FullName $testSources
        if ($LASTEXITCODE -ne 0) { throw '测试构建失败' }
        $arguments = @()
        if ($TestServer) { $arguments += $TestServer }
        if ($CaptureClient -and $Name -eq 'ClientTests') { $arguments += '--capture' }
        & $testBinary @arguments
        if ($LASTEXITCODE -ne 0) { throw "$Name 验收失败" }
    } finally {
        if (Test-Path -LiteralPath $testBinary) { Remove-Item -LiteralPath $testBinary }
    }
}
if ($Test) { Run-Test 'CollectorTests' }
if ($TestClient) { Run-Test 'ClientTests' }
if ($Package) {
    $zip = Join-Path $out "CampusAI-Windows-$arch.zip"
    $redistributables = @($core, $winforms, $loader) | ForEach-Object { Join-Path $out (Split-Path -Leaf $_) }
    Compress-Archive -LiteralPath (@($program, $licence, $ui) + $redistributables) -DestinationPath $zip -Force
    Write-Output $zip
}
