$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    flutter pub get
    if ($LASTEXITCODE -ne 0) { throw "flutter pub get failed" }
    flutter run -d chrome -t lib/main_v010.dart --web-port 5173 --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1
} finally {
    Pop-Location
}
