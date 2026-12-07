"""Validated, versioned import of the reviewed 480-item snapshot; no implicit migration."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from uuid import UUID, uuid5

from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent
BANK = ROOT / 'data/recall_bank'
SOURCE_COMMIT = '6bfc1c6403ee54857dfb490ec4b07bcd6d9d9bde'
TYPE_MAP = {'TRUE_FALSE': 'OX', 'MULTIPLE_CHOICE': 'CHOICE', 'SHORT_ANSWER': 'SHORT', 'ESSAY': 'ESSAY'}
EXPECTED = {'common_math1':96,'common_math2':72,'algebra':80,'calculus1':68,
            'probability_statistics':60,'calculus2':60,'geometry':44}
NAMESPACE = UUID('3eed0748-b743-4f38-ae6c-34c242c2ba50')


def payload_hash(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def load_bank(directory=BANK):
    questions, ids, courses = [], set(), {}
    for alias, count in EXPECTED.items():
        data = json.loads((directory / f'20261116_{alias}_draft.json').read_text(encoding='utf-8'))
        if len(data['questions']) != count:
            raise ValueError('COURSE_COUNT_MISMATCH')
        courses[data['subject']] = count
        for q in data['questions']:
            if q['id'] in ids or q['type'] not in TYPE_MAP:
                raise ValueError('QUESTION_ID_OR_TYPE_INVALID')
            ids.add(q['id'])
            for key in ('conceptCode','unitCode','course','prompt','correctAnswer','explanation','grading','provenance','mathAudit'):
                if not q.get(key):
                    raise ValueError('QUESTION_REQUIRED_FIELD_MISSING: '+q['id'])
            provenance = q['provenance']
            if (q.get('origin') != 'ORIGINAL_STUDY_STRONGER' or not provenance.get('creditLine')
                    or not provenance.get('curriculum',{}).get('achievementCodes')
                    or not q['mathAudit'].get('needsTeacherReview')):
                raise ValueError('QUESTION_PROVENANCE_OR_REVIEW_INVALID')
            if q['type'] in ('TRUE_FALSE','MULTIPLE_CHOICE'):
                options = q.get('options',[])
                if (len(options) != (2 if q['type']=='TRUE_FALSE' else 4)
                        or len({o['id'] for o in options}) != len(options)
                        or q['correctAnswer'] not in {o['id'] for o in options}
                        or any(not o['text'] for o in options)):
                    raise ValueError('INVALID_CHOICES')
            if q['type']=='ESSAY':
                weights = {p['key']:p['weight'] for p in q['expectedPoints']}
                if len(q['expectedPoints'])!=3 or weights!={'CONCEPT':.3,'REASON':.5,'MISCONCEPTION':.2}:
                    raise ValueError('INVALID_ESSAY_RUBRIC')
            questions.append(q)
    if len({q['conceptCode'] for q in questions})!=120 or Counter(q['type'] for q in questions)!=dict.fromkeys(TYPE_MAP,120):
        raise ValueError('BANK_COVERAGE_INVALID')
    return questions, courses


def import_bank(c, directory=BANK, *, status='ACTIVE'):
    if status not in ('DRAFT','APPROVED','ACTIVE'):
        raise ValueError('INVALID_IMPORT_STATUS')
    questions, courses = load_bank(directory)
    inserted = reused = 0
    with c.transaction():
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended('recall-bank-import-v1',0))")
        for q in questions:
            catalog = c.execute('SELECT pc.id AS concept_id,u.id AS unit_id,u.subject_id FROM public.concepts pc '
                'JOIN public.learning_units u ON u.id=pc.unit_id WHERE pc.code=%s AND u.code=%s AND pc.is_active AND u.is_active',
                (q['conceptCode'],q['unitCode'])).fetchone()
            if not catalog:
                raise ValueError('CONCEPT_UNIT_NOT_FOUND: '+q['conceptCode'])
            old = c.execute('SELECT * FROM public.recall_bank_versions WHERE question_id=%s ORDER BY version DESC LIMIT 1',
                            (q['id'],)).fetchone()
            sha = payload_hash(q)
            if old and old['payload_sha256'].strip()==sha:
                reused += 1
                continue
            version = old['version']+1 if old else 1
            # No import can promote a question to production or imply teacher approval.
            c.execute('INSERT INTO public.recall_bank_questions(id,status,production_public) VALUES(%s,%s,false) '
                      'ON CONFLICT(id) DO NOTHING',(q['id'],status))
            c.execute('INSERT INTO public.recall_bank_versions(id,question_id,version,subject_id,unit_id,concept_id,question_type,'
                      'payload,payload_sha256,source_commit) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                      (uuid5(NAMESPACE,f"{q['id']}:{version}:{sha}"),q['id'],version,catalog['subject_id'],catalog['unit_id'],
                       catalog['concept_id'],TYPE_MAP[q['type']],Jsonb(q),sha,SOURCE_COMMIT))
            inserted += 1
            c.execute('UPDATE public.recall_bank_questions SET updated_at=clock_timestamp() WHERE id=%s',(q['id'],))
    return {'inserted':inserted,'reused':reused,'questions':480,'concepts':120,
            'byType':dict.fromkeys(('OX','CHOICE','SHORT','ESSAY'),120),'courses':courses,'productionPublic':False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--validate-only',action='store_true')
    parser.add_argument('--status',choices=('DRAFT','APPROVED','ACTIVE'),default='ACTIVE')
    args=parser.parse_args()
    if args.validate_only:
        questions,courses=load_bank()
        print(json.dumps({'questions':len(questions),'courses':courses},ensure_ascii=False))
    else:
        # Run as the migration administrator; never uses an HTTP import route.
        from database import connect_db
        with connect_db() as c:
            print(json.dumps(import_bank(c,status=args.status),ensure_ascii=False))


if __name__=='__main__':
    main()
