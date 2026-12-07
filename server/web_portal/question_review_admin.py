"""Administrator CLI: explicit required-concept completeness and safe image review.

Uses the existing import_questions + Mapper approval flow; never approves a
candidate, activates a question or infers completeness from concept overlap.
"""
import argparse
from uuid import UUID

from database import connect_db
from feature_common import payload_hash
from question_assets import COLLECTION_OWNER_ID


def approve_scope(c, version_id, *, reviewer, note, complete, required_codes=()):
    if not complete or not reviewer.strip() or not note.strip():
        raise ValueError('EXPLICIT_COMPLETENESS_REVIEW_REQUIRED')
    version = c.execute('SELECT v.*,q.source_key FROM public.question_versions v '
                        'JOIN public.questions q ON q.id=v.question_id WHERE v.id=%s FOR SHARE OF v,q', (version_id,)).fetchone()
    if not version:
        raise ValueError('QUESTION_VERSION_NOT_FOUND')
    review=version.get('review') or {}
    if not review.get('checkedBy') or not all(review.get('checked',{}).get(k) is True for k in ('prompt','answer','explanation','classification')):
        raise ValueError('QUESTION_CONTENT_REVIEW_REQUIRED')
    mappings = c.execute(
        'SELECT cc.concept_code,cc.role,cc.status,cc.reviewed_by,mc.namespace,mc.unit_code '
        'FROM question_mapping.qm_jobs j JOIN question_mapping.qm_question_concepts cc ON cc.job_id=j.id '
        'JOIN question_mapping.qm_concepts mc ON mc.code=cc.concept_code '
        'WHERE j.source_key=%s AND j.version=%s ORDER BY cc.concept_code FOR SHARE OF cc',
        (version['source_key'], version['version_no'])).fetchall()
    if not mappings or any(m['status'] == 'CANDIDATE' for m in mappings):
        raise ValueError('UNRESOLVED_MAPPING_CANDIDATES')
    approved = [m for m in mappings if m['status'] == 'CONFIRMED']
    if not approved or any(not m['reviewed_by'] for m in approved) or not any(m['role'] == 'PRIMARY' for m in approved):
        raise ValueError('REVIEWED_PRIMARY_REQUIRED')
    if set(required_codes) - {m['concept_code'] for m in approved}:
        raise ValueError('REQUIRED_CONCEPT_NOT_CONFIRMED')
    for m in approved:
        if m['namespace'] == 'SERVICE' and not c.execute(
                'SELECT pc.id FROM public.concepts pc JOIN public.learning_units u ON u.id=pc.unit_id '
                'WHERE pc.code=%s AND u.subject_id=%s AND u.code=%s AND pc.is_active AND u.is_active',
                (m['concept_code'], version['subject_id'], m['unit_code'])).fetchone():
            raise ValueError('SERVICE_CONCEPT_CATALOG_MISMATCH')
    snapshot = [{'conceptCode': m['concept_code'], 'role': 'PRIMARY' if m['role'] == 'PRIMARY' else
                 'REQUIRED' if m['concept_code'] in required_codes else 'SUPPORTING'} for m in approved]
    sha = payload_hash(snapshot)
    old = c.execute('SELECT * FROM question_mapping.review_scopes WHERE question_version_id=%s', (version_id,)).fetchone()
    if old:
        if old['mapping_sha256'].strip() != sha:
            raise ValueError('REVIEW_SCOPE_IMMUTABLE_CREATE_NEW_QUESTION_VERSION')
        return old['id']
    scope = c.execute('INSERT INTO question_mapping.review_scopes(question_version_id,mapping_sha256,reviewed_by,review_note) '
                      'VALUES(%s,%s,%s,%s) RETURNING id', (version_id, sha, reviewer, note)).fetchone()['id']
    for m in snapshot:
        c.execute('INSERT INTO question_mapping.review_scope_concepts(scope_id,concept_code,role) VALUES(%s,%s,%s)',
                  (scope, m['conceptCode'], m['role']))
    return scope


def approve_asset(c, version_id, asset_id, *, role, reviewer, note):
    if role not in ('PROMPT', 'EXPLANATION') or not reviewer.strip() or not note.strip():
        raise ValueError('ASSET_CONTENT_REVIEW_REQUIRED')
    rows = c.execute('SELECT a.role,f.* FROM public.question_version_assets a JOIN public.file_assets f ON f.id=a.file_asset_id '
                     'WHERE a.question_version_id=%s AND a.file_asset_id=%s', (version_id, asset_id)).fetchall()
    if not rows or any(r['owner_id'] != COLLECTION_OWNER_ID or r['asset_kind'] != 'QUESTION_ASSET' or
                       r['visibility'] != 'PRIVATE' or r['status'] != 'READY' or not r['mime_type'].startswith('image/') for r in rows):
        raise ValueError('CURATED_READY_IMAGE_REQUIRED')
    if not any(r['role'] == role for r in rows) or (role == 'PROMPT' and any(r['role'] in ('EXPLANATION', 'EXPLANATION_SOURCE') for r in rows)):
        raise ValueError('PROMPT_MUST_NOT_INCLUDE_ANSWER_OR_EXPLANATION')
    old = c.execute('SELECT * FROM question_mapping.asset_delivery_reviews WHERE question_version_id=%s AND file_asset_id=%s',
                    (version_id, asset_id)).fetchone()
    if old:
        if old['role'] != role:
            raise ValueError('ASSET_REVIEW_IMMUTABLE')
        return
    c.execute('INSERT INTO question_mapping.asset_delivery_reviews(question_version_id,file_asset_id,role,reviewed_by,note) '
              'VALUES(%s,%s,%s,%s,%s)', (version_id, asset_id, role, reviewer, note))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['scope', 'asset', 'difficulty'])
    parser.add_argument('version_id', type=UUID)
    parser.add_argument('--reviewer', required=True)
    parser.add_argument('--note', required=True)
    parser.add_argument('--complete', action='store_true')
    parser.add_argument('--required-concepts', nargs='*', default=[])
    parser.add_argument('--asset-id', type=UUID)
    parser.add_argument('--role', choices=['PROMPT', 'EXPLANATION'])
    parser.add_argument('--difficulty', choices=['EASY', 'MEDIUM', 'HARD'])
    args = parser.parse_args()
    with connect_db() as c, c.transaction():
        if args.action == 'scope':
            print(approve_scope(c, args.version_id, reviewer=args.reviewer, note=args.note,
                                complete=args.complete, required_codes=args.required_concepts))
        elif args.action == 'asset':
            approve_asset(c, args.version_id, args.asset_id, role=args.role, reviewer=args.reviewer, note=args.note)
        else:
            if not args.difficulty or not args.note.strip() or not args.reviewer.strip():
                parser.error('difficulty, reviewer and note are required')
            c.execute('INSERT INTO question_mapping.review_difficulties(question_version_id,difficulty,reviewed_by,reason) '
                      'VALUES(%s,%s,%s,%s)', (args.version_id, args.difficulty, args.reviewer, args.note))


if __name__ == '__main__':
    main()
