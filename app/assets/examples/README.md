# 첨삭 화면 확인용 자료

feedback_live.json은 팀 AI 저장소의 `03_JSON_Schema/examples/07_feedback_result.live_example.json`(blob 1356ae9ea167d0fb9754d3f7ddf8b057106015de)을 그대로 보관한 팀 작성 변형 사례 P01_V4다. 실제 학생 제출 분석 결과가 아니다. 첨삭 결과에는 원본 사진/좌표가 없으므로 예시 저장소에서 표시 연습용 풀이 블록과 위치를 별도로 재구성한다. 원본 사진 또는 AI가 검출한 좌표로 표현하지 않는다.

TEAM으로 시작하는 유사 문제의 정답률은 원본 JSON에 적힌 시험용 가짜 값이다. UI에서는 실제 통계/등급으로 표시하지 않는다. 예시는 별도 미리보기 진입점과 데모 모드에서만 로드한다. 실서비스 저장소에 자동 대입하지 않는다.

evaluation_result.json은 서버 main 6f116e6의 contracts/ai_20261027/examples/02_evaluation_result.completed.example.json이며 공개 조회와 동일하게 modelIdentifier를 제외했다. evaluation_transcription.json은 기존 test/fixtures/live_transcription.json에서 같은 전사 ID의 version2/USER_EDIT/confirmed=true를 지정한 연결 시험용 자료다. 원본 사진은 없으므로 이미지 요청은 실패시키고 전사문을 보여준다. 실제 학생 제출/AI 실행이나 완료된 서버 통합 사례가 아니다. main_result_feedback_preview.dart에서만 명시적으로 모의 HTTP 클라이언트를 사용하며 main.dart의 실제 API 연결에는 사용하지 않는다.
