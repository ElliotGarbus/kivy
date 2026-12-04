# Builds seekafterstart.apk with the SDK command-line tools (no Gradle).
# Needs a JDK on PATH and ANDROID_HOME (default C:\Android\Sdk).
param(
    [string]$Sdk = $(if ($env:ANDROID_HOME) { $env:ANDROID_HOME } else { 'C:\Android\Sdk' }),
    [string]$BuildTools = '35.0.0',
    [string]$Platform = 'android-36'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$bt = Join-Path $Sdk "build-tools\$BuildTools"
$jar = Join-Path $Sdk "platforms\$Platform\android.jar"

function Run([string]$exe) {
    & $exe @args
    if ($LASTEXITCODE -ne 0) { throw "$exe failed ($LASTEXITCODE)" }
}

Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue
New-Item -ItemType Directory build\classes | Out-Null

Run "$bt\aapt2.exe" link -o build\base.apk -I $jar --manifest AndroidManifest.xml
Run javac --release 11 -classpath $jar -d build\classes `
    src\org\example\seekafterstart\MainActivity.java
$classes = Get-ChildItem -Recurse build\classes -Filter *.class |
    Resolve-Path -Relative
& "$bt\d8.bat" --release --min-api 24 --lib $jar --output build $classes
if ($LASTEXITCODE -ne 0) { throw "d8 failed ($LASTEXITCODE)" }
Push-Location build
Run "$bt\aapt.exe" add base.apk classes.dex
Pop-Location
Run "$bt\zipalign.exe" -f 4 build\base.apk build\aligned.apk

$ks = Join-Path $env:USERPROFILE '.android\debug.keystore'
if (-not (Test-Path $ks)) {
    $ks = 'build\debug.keystore'
    Run keytool -genkeypair -keystore $ks -storepass android -keypass android `
        -alias androiddebugkey -keyalg RSA -validity 10000 -dname 'CN=Android Debug'
}
Run "$bt\apksigner.bat" sign --ks $ks --ks-pass pass:android `
    --out seekafterstart.apk build\aligned.apk
Write-Output "built $PSScriptRoot\seekafterstart.apk"
