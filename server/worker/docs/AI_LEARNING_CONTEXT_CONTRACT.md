# AI 학습 범위 분류 계약

기준: learning-context-v1 / 2026-11-12. 서버 전용 어댑터다. 학생에게 분류 입력·승인 API를 제공하지 않는다.

## 전달할 파일과 식별자

- JSON Schema: [learning_context.schema.json](../contracts/learning_link/learning_context.schema.json)
- 검증 가능한 예시: [learning_context.example.json](../contracts/learning_link/learning_context.example.json)
- 기존 전사·평가 스키마는 변경하지 않는다. 분류는 워커 반환 객체의 형제 필드로 보낸다.
- `owner_id`, 실제 `learning_session_id`, 제출 ID·제출 교체 버전·바이트 해시,
  전사 버전 UUID, 작업 ID는 서버가 DB에서 바인딩한다. 모델이 지정하게 하지 않는다.
- `evaluation_result_id`는 선택이다. 전사 직후 분류에는 평가 ID가 필요 없다.
- 실제 모델과 프롬프트 버전은 어댑터가 `learningContextMeta`에 기록한다.
  모델의 자기 보고 신뢰도는 전문가 승인이나 숙달의 증거가 아니다.

```json
{
  "schemaVersion": "learning-context-v1",
  "datasetVersion": "2022.2026-10-31.v2",
  "items": [
    {
      "subjectCode": "MATH",
      "majorUnitCode": "MATH-2022-CM1",
      "unitCode": "MATH-2022-CM1-POLY",
      "conceptNamespace": "SERVICE",
      "conceptCode": "MATH-2022-CM1-POLY-001",
      "observation": "STUDENT_WORK",
      "importance": "CORE",
      "confidence": 0.9,
      "rationale": "학생이 동류항을 모아 계산한 과정이 확인됨.",
      "evidence": [
        {
          "fileId": "44444444-4444-4444-8444-444444444444",
          "page": 1,
          "pageInFile": 1,
          "blockId": "p1-b2",
          "itemIndex": 0
        }
      ],
      "knowledgeIds": [],
      "uncertainties": []
    }
  ]
}
```

예시 UUID는 실제 제출 파일 ID로 교체한다. `page`는 제출 전체의 1-based 페이지,
`pageInFile`은 해당 파일 내부의 1-based 페이지, `itemIndex`는 전사 문항의 0-based 인덱스다.
같은 문항에 여러 개념이 있으면 개념별 항목을 만든다. 한 분류는 최대 200항목이다.

## 카탈로그 조회와 두 개념 체계

회원·게스트 모두 서비스 Bearer 인증으로 다음 조회를 사용할 수 있다.

| 조회 | 용도 |
|---|---|
| `GET /api/v1/subjects` | 실제 subject UUID·code |
| `GET /api/v1/subjects/{subjectId}/units` | 실제 learning_units UUID·code·parentUnitId |
| `GET /api/v1/units/{unitId}/concepts` | 기존 SERVICE 개념 코드 |
| `GET /api/v1/curriculum/units` | 참고자료 단원과 datasetVersion |
| `GET /api/v1/curriculum/units/{unitCode}` | namespace, knowledge/standard, 실제 CH/S 세부 코드, 목표·가이드 |

현재 서비스 DB 계층은 `subjects.MATH → 과정 루트(CM1 등) → 영역(POLY 등)`이다.
`majorUnitCode`는 기존 과정 루트, `unitCode`는 그 자식 영역 코드다. 기존 선택 단원은
사용자 선택으로 유지하며, 분류를 그 한 단원으로 강제하지 않는다. 서버는 세션 과목과
실제 부모·자식 관계를 검사한다. 현재 활성 서비스 단원이 없는 참고 과정은 확정하지 않는다.

더 상세한 자료를 식별했다면 `referenceChapterId`, `referenceSubunitId`를 함께 보낸다.
예: `MATH-2022-CM1-POLY-CH01`, `MATH-2022-CM1-POLY-CH01-S01`.
014에서 기존 qm_knowledge 자료의 세부 계층을 별도 카탈로그 FK로 정규화했다.
영역·장·세부 단원과 승인된 지식 묶음이 모두 일치해야 한다. 명확하지 않으면 생략한다.

- SERVICE: `public.concepts`의 UUID FK로 저장한다. 외부 입력은 기존 `concepts.code`를 쓴다.
- REFERENCE_STAGING: `qm_concepts(namespace,code,unit_code)` FK로 별도 저장한다.
  SERVICE로 승격하거나 이름으로 변환하지 않는다.
- SERVICE→knowledge는 `qm_reference_links.status=CONFIRMED`만 사용한다.
  REFERENCE_STAGING 내부의 `CATALOG_EDGE`는 그 namespace 안에서만 참고자료 연결에 사용한다.
- 후보 bridge는 제외한다. `knowledgeIds`를 명시하면 승인된 관계에 속해야 한다.
  생략해도 서버가 승인된 관계에 있는 실제 학습목표·성취기준 FK를 연결한다.
- 기존 서비스 120개 개념은 설명·승인된 참고 연결이 없을 수 있다. 분류가 통과해도
  회상 출제 자료가 없으면 `RECALL_SOURCE_UNAVAILABLE`이 정상이다.

## 실제 워커 반환 계약

기존 adapter의 `run_transcription` 반환 객체에 다음 형제 필드를 추가할 수 있다.
전사 JSON 내부에 필드를 끼워 넣으면 기존 스키마에서 거부된다.

```python
result = {
    "ok": True,
    "transcription": transcription_v1,
    "pageImages": page_images,
    "learningContext": classification_json,
    "learningContextMeta": {
        "modelIdentifier": actual_model_identifier,
        "promptVersion": "team-classifier-v1"
    }
}
```

평가와 함께 보내려면 `run_evaluation` 반환 객체에서 `results`의 형제로 같은 두 필드를 보낸다.
서버가 평가 문항을 저장한 후 그 평가 ID를 선택적으로 연결한다. 문항별 evaluation JSON이나
LLM 채점 raw JSON에 이 필드를 넣지 않는다. 한 제출의 분류 전체를 최초 한 번 반환한다.

실제 경로는 `worker.transcribe/evaluate → enqueue_classification → begin_classification → store_classification`이다.
전사 FK 저장과 분류 접수는 같은 트랜잭션이다. 모델·프롬프트 메타데이터가 빠진 외부
분류는 원본을 보존하고 `PROMPT_PROVENANCE_MISSING`으로 보류한다.

별도 분류 호출도 구현돼 있다. `LEARNING_CLASSIFICATION_ENABLED=true`와 기존 AI 워커 설정을
사용하면 전사 저장 시 PENDING 작업을 예약하고 워커가 기존 `AIClient.ask_json`으로 처리한다.
카탈로그와 제출 전사를 데이터로 전달하고, 코드·근거는 서버가 다시 검사한다.
별도 durable lease·heartbeat·재시도 한도가 있으며 오래된 lease는 저장할 수 없다.
모델 호출 중 DB 트랜잭션을 유지하지 않는다.

## 검증과 상태

| 상태 | 의미 |
|---|---|
| PENDING | 모델 호출 전에 예약한 버전, 비동기 처리 대기/진행 |
| VALIDATED | 모든 저장 항목이 서버 정책을 통과함. 전문가 검수 상태 아님 |
| PARTIAL | 유효 항목은 채택, 불확실/잘못된 항목은 보류 |
| NEEDS_REVIEW | 채택 가능한 항목 없음, 원본·항목 오류 보존 |
| INVALID | JSON 구조·데이터셋 버전 오류, 원본 보존 |
| UNAVAILABLE | AI 미설정. 임의 분류를 만들지 않음 |
| FAILED | 호출/처리 오류. 안전한 오류 코드만 공개 |
| SUPERSEDED | 더 최신 전사로 대체된 결과. 현재 학습 범위에 사용하지 않음 |

서버는 활성 코드, 세션 과목, 단원 계층, namespace, 제출 파일·페이지·문항·블록,
STUDENT/PRINTED 근거 종류, 비어 있지 않은 근거, 전사 low confidence를 검사한다.
초기 정책의 confidence 하한 0.70은 추가 보류 조건이다. 이 값만으로 승인하지 않는다.
불확실성, 낮은 전사 신뢰도, 잘못된 코드·계층·근거는 채택하지 않는다.
유효한 형제 항목까지 일괄 수동 검수로 묶지 않는다.

주요 오류: `CLASSIFICATION_SCHEMA_INVALID`, `DATASET_VERSION_MISMATCH`,
`SUBJECT_OUT_OF_SCOPE`, `UNIT_HIERARCHY_INVALID`, `REFERENCE_HIERARCHY_INVALID`,
`SERVICE_CONCEPT_INVALID`, `REFERENCE_CONCEPT_INVALID`, `KNOWLEDGE_LINK_NOT_APPROVED`,
`EVIDENCE_INVALID`, `LOW_CONFIDENCE_EVIDENCE`, `MODEL_UNCERTAINTY`, `LOW_MODEL_CONFIDENCE`.
학생 조회는 오류 코드·항목 번호를 제공하며 AI 원본이나 내부 프롬프트는 노출하지 않는다.

`AUTO_ADOPTED`인 `STUDENT_WORK + CORE` 항목만 기본 학습 집합 S에 들어간다.
PRINTED_PROBLEM, SUPPORTING은 관찰 정보로 조회할 수 있지만 기본 복습 범위를 늘리지 않는다.
`expertReviewed=false`, `mastery=null`은 자동 채택 뒤에도 유지한다.

## 재시도·재분류·여러 제출

- 예약 키는 `(owner, requestId)`. 같은 내용 재시도는 같은 레코드를 재사용하고 변경된 원본은 충돌이다.
- 자동 분류는 전사 버전별, 번들 분류는 작업별 고정 요청 UUID를 사용한다.
- 새 요청 UUID로 재분류하면 새 분류 버전이다. 요청할 때 순서를 예약한다.
- 최신 전사의 가장 높은 **요청 버전**만 현재 값이다. 재분류 PENDING 동안 이전 버전은
  현재 학습 범위에서 제외한다. 늦게 끝난 예전 요청이 최신 값을 덮어쓰지 않는다.
- 유효한 제출들의 현재 분류를 합치고 `(namespace, conceptCode)`로 중복 제거한다.
  교체된 제출·관리자가 무효화한 제출은 제외한다. 일부 제출이 미완료이면 세션은 PARTIAL일 수 있다.
- 이미 출제한 회상·복습의 FK와 snapshot은 그대로 남는다.

신뢰된 운영 도구 `manage_learning_context.py`는 owner·실제 제출/전사 UUID·request UUID·모델·프롬프트
버전을 모두 명시해 접수/가져오기를 수행한다. DB 연결 권한이 있는 서버 담당자만 실행한다.
새 요청은 별도 호출을 예약하고 `--input`을 주면 검증·저장한다. 운영 DB에는 이번 작업 중 실행하지 않았다.

```bash
.venv/bin/python manage_learning_context.py --owner OWNER_UUID --submission SUBMISSION_UUID \
  --transcription-version TRANSCRIPTION_VERSION_UUID --request-id REQUEST_UUID \
  --model ACTUAL_MODEL --prompt-version team-classifier-v1 --input classification.json
```
