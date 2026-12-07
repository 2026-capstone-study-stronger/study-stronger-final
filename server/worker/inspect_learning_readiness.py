"""Read-only counts, without student data, secrets, schema changes or AI calls."""
import argparse
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from database import connect_db


def inspect(c):
    report={'checkedAt':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'readOnly':True,'providerCalls':False}
    report['migrations']=c.execute("SELECT to_regclass('public.auth_sessions') IS NOT NULL AS auth_013,"
                                  "to_regclass('public.learning_classifications') IS NOT NULL AS learning_014").fetchone()
    report['questionTotals']=c.execute('SELECT status,count(*) AS count FROM public.questions GROUP BY status ORDER BY status').fetchall()
    report['latestVersions']=c.execute(
        'SELECT q.status,v.delivery_ready,v.content_mode,v.text_transcription_pending,count(*) AS count '
        'FROM public.questions q JOIN public.question_versions v ON v.question_id=q.id '
        'WHERE v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id) '
        'GROUP BY q.status,v.delivery_ready,v.content_mode,v.text_transcription_pending '
        'ORDER BY q.status,v.delivery_ready,v.content_mode').fetchall()
    report['mappingStates']=c.execute('SELECT status,role,count(*) AS count FROM question_mapping.qm_question_concepts '
                                      'GROUP BY status,role ORDER BY status,role').fetchall()
    report['referenceStates']=c.execute('SELECT mc.namespace,r.status,count(*) AS count FROM question_mapping.qm_reference_links r '
                                       'JOIN question_mapping.qm_concepts mc ON mc.code=r.concept_code GROUP BY mc.namespace,r.status '
                                       'ORDER BY mc.namespace,r.status').fetchall()
    report['catalog']=c.execute('SELECT namespace,count(*) AS count FROM question_mapping.qm_concepts GROUP BY namespace ORDER BY namespace').fetchall()
    report['activeReadyLatestCount']=c.execute(
        "SELECT count(*) AS n FROM public.questions q JOIN public.question_versions v ON v.question_id=q.id WHERE q.status='ACTIVE' "
        'AND v.delivery_ready AND v.version_no=(SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id)').fetchone()['n']
    report['reviewScopes']=None
    if report['migrations']['learning_014']:
        report['reviewScopes']=c.execute('SELECT count(*) AS n FROM question_mapping.review_scopes').fetchone()['n']
    report['limitations']=['Counts are DB metadata, not file-byte or expert content verification.',
                          'No session-specific eligibility claimed. Completeness and all required concepts must also be verified.',
                          'Missing 014 is reported as null reviewScopes; no migration was applied.']
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    with connect_db() as c,c.transaction():
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        report=inspect(c)
    content=json.dumps(report,ensure_ascii=False,indent=2)+'\n'
    if args.output:args.output.write_text(content,encoding='utf-8')
    print(content)


if __name__=='__main__':main()
