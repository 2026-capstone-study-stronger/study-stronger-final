"""008 저장 기반 존재/컬럼 검사. 조회만 하며 마이그레이션·데이터 삽입 없음."""
import json
import sys
from database import connect_db,DatabaseConfigurationError,database_error_message
import psycopg

NEW_TABLES=['session_activity_segments','submission_pages','transcription_versions','transcription_pages',
 'transcription_blocks','transcription_confirmations','evaluation_job_outcomes','evaluation_criteria',
 'evaluation_errors','evaluation_result_concepts','evaluation_evidence','evaluation_recommendations',
 'recall_missing_concepts','review_task_runs','assessment_answer_batches']
EXPECTED={'evaluation_results':['contract_version','api_payload','transcription_version_id','score_value','grade','feedback_text','next_direction'],
 'recall_attempts':['session_id','activity_date','set_no','api_payload','result_payload'],
 'recall_answers':['expected_points','input_seconds','verdict','covered_points','missing_points'],
 'review_tasks':['origin','cycle_no','source_recall_id','next_due_date','api_payload'],
 'assessment_answer_revisions':['batch_id','choice_no','answer_seconds']}

def verify():
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        names={r['table_name'] for r in c.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'").fetchall()}
        cols={}
        for r in c.execute("SELECT table_name,column_name FROM information_schema.columns WHERE table_schema='public'").fetchall():cols.setdefault(r['table_name'],set()).add(r['column_name'])
        missing_tables=sorted(set(NEW_TABLES)-names)
        missing_columns={t:sorted(set(cs)-cols.get(t,set())) for t,cs in EXPECTED.items() if set(cs)-cols.get(t,set())}
        return {'status':'ok' if not missing_tables and not missing_columns else 'migration_required',
                'tableCountVisibleToApp':len(names),'newTableCount':len(NEW_TABLES),'missingTables':missing_tables,'missingColumns':missing_columns,
                'evaluationCalculation':'NOT_CONNECTED','expCalculation':'NOT_CONFIGURED','ratingCalculation':'NOT_CONFIGURED'}

if __name__=='__main__':
    try:
        result=verify();print(json.dumps(result,ensure_ascii=False,indent=2));sys.exit(0 if result['status']=='ok' else 1)
    except (psycopg.Error,DatabaseConfigurationError) as exc:
        print(database_error_message(exc) if isinstance(exc,psycopg.Error) else str(exc),file=sys.stderr);sys.exit(1)
