# 문항–개념–학습자료 연결 모듈

이 디렉터리는 2026-11-01 v1과 프로토타입의 통합 브랜치를 기존 서버에 연결한 코드다. 실제 기출 JSON·이미지·검수 대기열·문항 DB는 저장소에 포함하지 않는다. 전체 적용 절차와 검증 범위는 [통합 안내](../docs/CURRICULUM_DB_INTEGRATION.md)를 따른다.

- 공식 성취기준/학습목표/가이드: `data/curriculum_2022/curriculum.json`.
- 기존 서비스 개념 120개: `data/curriculum_mapping/legacy_concepts.json`.
- 기존 개념→참고자료 제안 40개: `reference_bridge_proposals.json`. 모두 CANDIDATE.
- 기존 코드와 세부 개념 963개는 SERVICE / REFERENCE_STAGING으로 구분한다.
- 원본 문항 ACTIVE/DRAFT와 매핑 CANDIDATE/CONFIRMED는 독립 상태다.
- L1~L3는 자체 학습목표이며 공식 A~E 및 앱 A/B/C와 자동 환산하지 않는다.

프로토타입 PostgreSQL에는 011/012 이관 후 `initialize_curriculum.py` 또는 설치 스크립트로 참고자료를 초기화한다. `import_questions.py --with-mapping`은 문항·자산 메타데이터·매핑 후보를 같은 트랜잭션에 저장한다. 원문 파일 복사는 해시 주소를 사용하며 DB 실패 시 참조 없는 파일이 남을 수 있다.

별도 관리자 SQL로 입력된 버전은 outbox에 남는다. 관리자 DB 환경에서 `python mapping_outbox.py --limit 1000`으로 처리한다. HTTP 서버의 앱 계정에는 매핑 승인·입력 권한을 주지 않는다. 검수는 관리자 CLI로 진행하며, `fastapi_adapter.create_router()`는 관리자 인증을 마련한 호스트에서만 선택적으로 장착할 수 있다. 현재 앱에는 장착하지 않는다.

독립 SQLite 시험:

```bash
python -m curriculum_mapper --db /tmp/mapping.sqlite init
python -m curriculum_mapper --db /tmp/mapping.sqlite ingest tests/fixtures/mapping_question.json
python -m curriculum_mapper --db /tmp/mapping.sqlite summary
```

승인 CLI는 `python -m curriculum_mapper --help`를 참고한다. PostgreSQL URL은 비밀값이므로 채팅이나 Git에 남기지 않는다. 서버가 실제 학생에게 제공할 기출은 `public.questions.status`, 최신 버전, `delivery_ready`, 확정 매핑을 조합해 조회한다. 독립 Mapper의 원본 상태 스냅샷을 공개 여부의 기준으로 사용하지 않는다.

이미지/모델 연결은 `worker_adapter.run_model_job()`의 predictor 함수로 붙일 수 있다. 이 통합은 실제 AI 호출을 수행하지 않는다. 이미지가 없으면 이미지 근거를 만들어내지 않고 NEEDS_INPUT으로 남긴다. 같은 출처·버전의 내용 변경은 거부하고, 새 버전에는 기존 승인을 상속하지 않는다.
