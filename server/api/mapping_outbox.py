"""Map administrator-created future versions from the same DB, without an AI call."""
import argparse
import json

from curriculum_mapper import Mapper, MappingError
from database import connect_db


def drain(c, limit=100):
    done=failed=0
    for _ in range(limit):
        with c.transaction():
            event=c.execute("SELECT * FROM question_mapping.qm_server_outbox WHERE state IN ('PENDING','FAILED') AND attempts<3 "
                            'ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED').fetchone()
            if not event: break
            try:
                with c.transaction():
                    row=c.execute('SELECT v.import_payload,v.collection_provenance,v.version_no,v.format,v.prompt_text,v.choices,v.answer_spec,v.explanation,'
                                  'q.source_key,q.source_type,q.source_metadata,q.status,s.code AS subject_code,u.code AS unit_code '
                                  'FROM public.question_versions v JOIN public.questions q ON q.id=v.question_id '
                                  'JOIN public.subjects s ON s.id=v.subject_id LEFT JOIN public.learning_units u ON u.id=v.unit_id '
                                  'WHERE v.id=%s',(event['question_version_id'],)).fetchone()
                    if not row: raise MappingError('SOURCE_VERSION_NOT_FOUND')
                    payload=row['import_payload']
                    if not payload:
                        codes=c.execute('SELECT c.code FROM public.question_version_concepts x JOIN public.concepts c ON c.id=x.concept_id '
                                        'WHERE x.question_version_id=%s ORDER BY c.code',(event['question_version_id'],)).fetchall()
                        payload={'sourceKey':row['source_key'],'version':row['version_no'],'sourceType':row['source_type'],
                                 'sourceMetadata':row['source_metadata'],'status':row['status'],'subjectCode':row['subject_code'],
                                 'unitCode':row['unit_code'],'conceptCodes':[r['code'] for r in codes],
                                 'format':row['format'],'prompt':row['prompt_text'],'choices':row['choices'],
                                 'correctAnswer':str(row['answer_spec']['value']),'explanation':row['explanation']}
                    Mapper(connection=c).ingest(payload,row['collection_provenance'])
                c.execute("UPDATE question_mapping.qm_server_outbox SET state='DONE',attempts=attempts+1,last_error=NULL,processed_at=now() "
                          'WHERE question_version_id=%s',(event['question_version_id'],))
                done+=1
            except MappingError:
                c.execute("UPDATE question_mapping.qm_server_outbox SET state='FAILED',attempts=attempts+1,last_error='MAPPING_INPUT_CONFLICT',processed_at=now() "
                          'WHERE question_version_id=%s',(event['question_version_id'],))
                failed+=1
    return {'done':done,'failed':failed}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit',type=int,default=100)
    args=parser.parse_args()
    if not 1<=args.limit<=1000: parser.error('limit은 1~1000이어야 합니다.')
    with connect_db() as c:
        print(json.dumps(drain(c,args.limit)))
