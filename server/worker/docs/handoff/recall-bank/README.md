# UI·API 팀원 전달 안내

서버에는 480문항과 실제 AI 채점까지 반영되어 있습니다.
기존 APK 화면의 연결은 별도 Flutter 작업입니다.
테스트 API 기준 주소는 `https://v010.15-134-69-148.sslip.io/api/v1`입니다.
운영 서버에는 이번 기능을 배포하지 않았습니다.

## 전달 파일

- UI_PREVIEW.html: 브라우저에서 바로 여는 5상태 화면 예시. 합성 데이터이며 서버에 전송하지 않습니다.
- recall_bank_page.dart: 네 유형 선택·답안 입력·제출·채점 조회·피드백·검토 대기·출처·기록을 연결한 Flutter 화면.
- recall_bank_api.dart: 기존 서비스 Bearer 토큰을 사용하는 API 클라이언트.
- RECALL_BANK.openapi.json: 새 API 명세.
- requests.http: 단계별 API 호출 예시. 먼저 실제 본인 sessionId와 서비스 토큰을 설정합니다.
- RECALL_BANK_INTEGRATION.md: 필드·오류·DB·BKT 인계 상세.
- RECALL_BANK_LIVE_20261116.md: 250개 서버 검사, AI 원본 8개 검사, 실제 AI 검증 결과.
- RECALL_BANK_VALIDATION.json: 계정 식별자와 원본 로그를 제외한 검증 요약.

전달 ZIP에서는 flutter/, api/, docs/ 경로로 정리되어 있습니다.
소스 저장소에서는 Flutter 파일이 flutter_example/에 있습니다.
이 예시에는 API 키나 실제 사용자 로그인 토큰이 포함되어 있지 않습니다.

## Flutter 화면 연결

기존 앱의 `http` 패키지와 Material 위젯을 사용합니다.
두 Dart 파일을 같은 디렉터리로 복사한 뒤 산출물 평가가 끝난 학습 세션에서 화면을 엽니다.
UUID는 앱의 기존 UUID v4 생성 함수를 주입합니다.

```dart
final recallApi = RecallBankApi(apiBaseUrl, serviceAccessToken);
Navigator.of(context).push(MaterialPageRoute(
  builder: (_) => RecallBankPage(
    api: recallApi,
    sessionId: evaluatedSessionId,
    newRequestId: () => const Uuid().v4(),
    onAuthenticationExpired: refreshOrReturnToLogin,
  ),
));
```

`Uuid`는 예시이며 프로젝트의 기존 UUID helper로 대체할 수 있습니다.
기존 기록을 다시 열려면 initialAttemptId를 전달합니다.
로그인 토큰은 기존 보안 저장소·갱신 처리를 재사용합니다.
401 콜백에서 토큰을 갱신한 뒤 새로운 토큰의 API 인스턴스로 위젯을 갱신하고
저장된 recallAttemptId를 다시 조회합니다. 생성/제출 요청을 새 ID로 중복 생성하지 않습니다.
API 클라이언트의 생성·close는 호출한 앱 코드에서 관리합니다.

## 화면별 연동

| 화면 | 호출/상태 | 표시 |
|---|---|---|
| 시작 | config → sessions/{id}/concepts | 확인된 학습 개념 수, 네 유형 선택 |
| 문제 풀이 | POST attempts → READY | prompt·choices만 표시, 정답·해설은 없음 |
| 제출 | POST attempts/{id}/answers | 모든 questionNo를 한 번씩 전송, 빈 답안은 빈 문자열 |
| 채점 대기 | GRADING → GET attempt | 2초마다 조회. 화면을 닫아도 답안은 저장됨 |
| 피드백 | COMPLETED | 판정·score/maxScore·피드백 5항목 |
| 검토 대기 | NEEDS_REVIEW | 점수 미확정. null을 0점으로 바꾸지 않음 |
| 지난 기록 | GET attempts?sessionId=... | 본인 세션 기록만 조회 |
| 출처 | questions/{id}/provenance | 제작 주체와 교육과정·참고기관 구분 |

유형 코드는 OX / CHOICE / SHORT / ESSAY입니다.
예시 UI는 선택 유형별 1문항, 기본 3문항입니다. API는 합계 1~10문항을 지원합니다.
문항 순서가 유형 선택 순서와 같다고 가정하지 말고 응답 questionNo를 그대로 사용하세요.
객관식과 O/X는 보기의 text가 아닌 id를 보냅니다.
이 유형의 correctConcept.modelAnswer도 정답 보기 ID이므로 표시할 때 choices의 text로 변환합니다.
제공한 Flutter 화면에 이 변환이 포함되어 있습니다.
서술형은 의미 유사도를 점수로 표시하지 않습니다.

네트워크 오류로 제출 성공 여부가 불분명하면 입력 답안을 동결하고 동일 답안으로 재시도합니다.
예시 화면은 같은 출제 요청 UUID와 동결된 답안을 재사용합니다.
화면 종료 시 조회 timer를 취소하며 서버의 채점 작업을 취소하지 않습니다.

## 피드백 매핑

- wellUnderstood[]: studentQuote와 explanation.
- missing[]: description.
- misunderstood[]: studentQuote와 reason.
- correctConcept: modelAnswer와 explanation.
- nextLearningQuestion: 학생에게 다시 생각해 볼 질문.

studentQuote를 앱이 임의로 보완하거나 새로 만들지 않습니다.
시험 단계이므로 교사 최종 검수 전임을 표시합니다.
난이도는 현재 null이며 쉬움/보통/어려움으로 추정해서 표시하지 않습니다.
기존 복습·기출 화면과 BKT 계산 흐름은 변경하지 않습니다.

## 오류 처리

| 코드/HTTP | 앱 처리 |
|---|---|
| 401 | 기존 서비스 토큰 갱신 또는 로그인 안내 |
| 404 | 본인에게 제공되는 기록이 없다는 안내 |
| LEARNING_CONTEXT_NOT_READY 409 | 산출물 평가 완료 및 학습 개념 확인 안내 |
| RECALL_SOURCE_UNAVAILABLE 409 | 다른 유형을 선택하도록 안내 |
| RECALL_ALREADY_SUBMITTED 409 | 기존 저장된 출제 결과 재조회 |
| RECALL_REQUEST_CONFLICT 409 | 다른 조건에 같은 요청 UUID를 쓰지 않기 |
| INVALID_CHOICE_ID 400 | 응답 choices[].id를 그대로 사용 |
| RECALL_BANK_DISABLED/NOT_INSTALLED 503 | 기능 준비 중 안내 |

## 확인 범위

서버·실제 HTTPS·실제 AI 검증은 완료되었습니다.
이 Flutter 화면 예시는 정적 검토했으며, 현재 작업 환경에 Flutter SDK가 남아 있지 않아
Flutter analyze·위젯 테스트·Android/iOS 실기기 빌드는 실행하지 못했습니다.
팀 앱의 테마·라우팅·토큰 갱신 방식에 맞춰 연결 후 실행 검증이 필요합니다.
