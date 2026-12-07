$ErrorActionPreference = 'Stop'
$appDirectory = Join-Path $PSScriptRoot '../app'
Push-Location $appDirectory
try {
    flutter pub get --enforce-lockfile
    if ($LASTEXITCODE -ne 0) { throw 'Dependency restore failed. Check Flutter setup and Windows symlink support.' }
    flutter build apk --debug --no-pub -t lib/main_v010.dart --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
    if ($LASTEXITCODE -ne 0) { throw 'APK build failed.' }
    Write-Host 'APK: app/build/app/outputs/flutter-apk/app-debug.apk'
} finally {
    Pop-Location
}
