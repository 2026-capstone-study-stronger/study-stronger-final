#!/usr/bin/env bash
set -euo pipefail
v010_adb="${ANDROID_SDK_ROOT}/platform-tools/adb"
test -x "$v010_adb"
mkdir -p artifacts
trap 'status=$?; if (( status != 0 )); then "$v010_adb" exec-out screencap -p > artifacts/android-failure.png || true; fi' EXIT
drive=(flutter drive --keep-app-running --driver=test_driver/live_ui_driver.dart --target=integration_test/live_grades_test.dart -d emulator-5554 --dart-define=RUN_LIVE_UI_TESTS=true --dart-define=LIVE_BKT_QUESTION_ID=002d02fd-0a9d-44e2-b760-25a2b53b3997 --dart-define=API_BASE_URL=https://v010.15-134-69-148.sslip.io/api/v1)
export LIVE_UI_REPORT=artifacts/android-save.json LIVE_UI_IMAGE_PREFIX=android-save
"${drive[@]}"
"$v010_adb" shell pm path com.example.study_stronger
"$v010_adb" exec-out screencap -p > artifacts/android-saved.png
"$v010_adb" shell am force-stop com.example.study_stronger
export LIVE_UI_REPORT=artifacts/android-reopen.json LIVE_UI_IMAGE_PREFIX=android-reopen
"${drive[@]}"
"$v010_adb" exec-out screencap -p > artifacts/android-restored.png
python3 - <<'PY'
import json
from pathlib import Path
first=json.loads(Path('artifacts/android-save.json').read_text())
second=json.loads(Path('artifacts/android-reopen.json').read_text())
assert first['passed'] and second['passed']
assert first['phase']=='created' and second['phase']=='restored'
assert first['ownerId']==second['ownerId']
assert first['grades']==second['grades']
assert first['observationCount']==second['observationCount']>0
Path('artifacts/android-cold-restart.json').write_text(json.dumps({
 'passed':True,'sameOwner':True,'ownerId':first['ownerId'],
 'gradesPreserved':True,'learningObservationsPreserved':True,
 'storage':'existing FlutterSecureStorage','mockTransport':False,
 'apiBase':first['apiBase']},indent=2)+'\n')
print('Actual Android force-stop and secure session restoration verified')
PY
