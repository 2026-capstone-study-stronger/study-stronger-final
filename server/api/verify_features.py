"""007 적용 상태를 읽기 전용으로 확인한다. python verify_features.py"""
import json
from database import connect_db

TABLES=['processing_jobs','rubric_versions','transcriptions','evaluation_results','recall_attempts','recall_answers',
        'review_tasks','questions','question_versions','question_version_concepts','assessment_runs','assessment_items',
        'assessment_answer_revisions','policy_versions','exp_ledger','user_growth']


def verify():
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        identity=c.execute('SELECT current_database() AS database,current_user AS username').fetchone()
        tables={}
        for name in TABLES:
            exists=c.execute('SELECT to_regclass(%s) AS table_name',('public.'+name,)).fetchone()['table_name'] is not None
            tables[name]={'exists':exists}
            if exists:
                tables[name]['count']=c.execute('SELECT count(*) AS n FROM public.'+name).fetchone()['n']
        ok=all(row['exists'] for row in tables.values())
    return {'status':'ok' if ok else 'migration_required',**identity,'tables':tables,
            'aiAdapter':'NOT_CONNECTED','expCalculation':'NOT_CONFIGURED','rating':'NOT_IMPLEMENTED'}


if __name__=='__main__':
    result=verify()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['status']=='ok' else 1)
