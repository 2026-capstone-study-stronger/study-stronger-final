"""서버 관리용 JSON 검증/저장 도구. 예시를 자동 seed하지 않는다."""
import argparse,json,sys
from pathlib import Path
from uuid import UUID
import psycopg
from database import connect_db,DatabaseConfigurationError,database_error_message
from prototype_contracts import validate,ContractError
from prototype_storage import save_transcription,save_evaluation,save_recall,save_review


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('kind',choices=['transcription','evaluation','recall','review'])
    p.add_argument('file',type=Path)
    p.add_argument('--validate-only',action='store_true')
    p.add_argument('--owner-id',type=UUID,help='저장 시 필수인 신뢰된 사용자 UUID. 자동 개발 사용자 선택 없음.')
    p.add_argument('--activity-date',help='회상 기록의 실제 사용자 현지 날짜 YYYY-MM-DD')
    a=p.parse_args()
    try:
        payload=json.loads(a.file.read_text(encoding='utf-8-sig'));validate(a.kind,payload)
        if a.validate_only:print('JSON contract valid (database not changed)');return 0
        if a.owner_id is None:p.error('storage requires explicit --owner-id')
        if a.kind=='recall' and not a.activity_date:p.error('recall requires --activity-date')
        with connect_db() as c:
            if a.kind=='recall':record=save_recall(c,a.owner_id,payload,a.activity_date)
            else:record={'transcription':save_transcription,'evaluation':save_evaluation,'review':save_review}[a.kind](c,a.owner_id,payload)
        print(json.dumps({'status':'stored','recordId':str(record)},ensure_ascii=False));return 0
    except (ContractError,ValueError,OSError) as exc:
        print('저장 실패: '+str(exc),file=sys.stderr);return 1
    except (psycopg.Error,DatabaseConfigurationError) as exc:
        print(database_error_message(exc) if isinstance(exc,psycopg.Error) else str(exc),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
