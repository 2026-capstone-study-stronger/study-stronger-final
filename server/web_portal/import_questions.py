"""관리자용 검수 문항 등록: python import_questions.py data/questions_sample.json

DB_USER/DB_PASSWORD를 관리자 연결로 지정하여 별도 실행한다. 서버 앱 권한으로는 등록 불가.
같은 sourceKey/version의 다른 내용은 덮어쓰지 않는다.
"""
import argparse
import json
from pathlib import Path
import os
import re
from collections import Counter
from typing import Literal

from pydantic import Field, model_validator
from psycopg.types.json import Jsonb

from database import connect_db
from feature_common import payload_hash
from local_study import StrictModel
from question_bank import canonical_answer
from question_assets import QuestionAssets, relative_file
from curriculum_mapper import Mapper


class Choice(StrictModel):
    id: str=Field(min_length=1,max_length=32)
    text: str=Field(min_length=1,max_length=10000)


class Asset(StrictModel):
    role: Literal['PROMPT','EXPLANATION']
    file: str=Field(min_length=1,max_length=500)
    sha256: str=Field(pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def safe_path(self):
        relative_file(self.file)
        return self


class ReviewChecks(StrictModel):
    prompt: bool=False
    answer: bool=False
    explanation: bool=False
    classification: bool=False


class Review(StrictModel):
    extractedBy: str | None=None
    checkedBy: str | None=None
    checked: ReviewChecks=Field(default_factory=ReviewChecks)
    notes: str | None=None


class QuestionImport(StrictModel):
    sourceKey: str=Field(min_length=1,max_length=160)
    version: int=Field(default=1,ge=1)
    sourceType: Literal['OFFICIAL','AI_PREGENERATED','AUTHORED','TEST_FIXTURE']
    sourceMetadata: dict=Field(default_factory=dict)
    subjectCode: str='MATH'
    unitCode: str | None=None
    conceptCodes: list[str]=Field(default_factory=list,max_length=100)
    format: Literal['INTEGER','CHOICE']
    prompt: str=Field(min_length=1,max_length=50000)
    choices: list[Choice]=Field(default_factory=list,max_length=20)
    correctAnswer: str=Field(min_length=1,max_length=256)
    explanation: str | None=Field(default=None,max_length=50000)

    examSource: Literal['KICE','EDU_OFFICE','OTHER_PAST','AI_GENERATED'] | None=None
    correctRate: float | None=Field(default=None,ge=0,le=1,allow_inf_nan=False,strict=True)
    correctRateSource: str | None=None
    correctRateSourceUrl: str | None=None
    aiDifficultyEstimate: dict | None=None
    typeCode: str | None=Field(default=None,max_length=128)
    typeNameRaw: str | None=None
    misconceptionIds: list[str]=Field(default_factory=list,max_length=100)
    assets: list[Asset]=Field(default_factory=list,max_length=100)
    # Preserve the original twelve-field administrator importer contract.
    # v0.3 files must supply their explicit source status and review object.
    status: Literal['DRAFT','ACTIVE','RETIRED']='ACTIVE'
    review: Review | None=None

    @model_validator(mode='after')
    def valid_answer(self):
        if self.format=='INTEGER':
            if self.choices: raise ValueError('정수형 문제에 보기를 넣을 수 없습니다.')
            canonical_answer(self.format,self.correctAnswer)
        else:
            ids=[c.id for c in self.choices]
            if len(ids)<2 or len(ids)!=len(set(ids)) or self.correctAnswer not in ids:
                raise ValueError('서로 다른 보기 2개 이상과 유효한 정답 보기 ID가 필요합니다.')
        if len(self.conceptCodes)!=len(set(self.conceptCodes)):
            raise ValueError('개념 코드는 중복될 수 없습니다.')
        if self.review and self.status == 'ACTIVE':
            if not (self.review.checkedBy and self.review.checkedBy.strip()
                    and all(self.review.checked.model_dump().values())):
                raise ValueError('ACTIVE에는 검수자와 네 가지 검수 확인이 필요합니다.')
        if self.assets and (self.review is None or 'status' not in self.model_fields_set):
            raise ValueError('이미지 수집본에는 명시적 status와 review가 필요합니다.')
        if len({a.file for a in self.assets}) != len(self.assets):
            raise ValueError('문항의 자산 경로가 중복되었습니다.')
        if self.correctRate is not None and not (self.correctRateSource and self.correctRateSourceUrl):
            raise ValueError('관측 정답률에는 출처와 URL이 필요합니다.')
        if self.correctRateSourceUrl and not re.match(r'^https?://', self.correctRateSourceUrl):
            raise ValueError('정답률 URL은 http 또는 https여야 합니다.')
        return self


def import_question(c,body: QuestionImport, *, inventory=None, assets=None, mapping=False):
    inventory = dict(inventory or {})
    inventory.pop('question', None)  # Canonical input is stored separately; preserve all other evidence.
    if body.assets and assets is None:
        raise ValueError('이미지 자산 검증·비공개 저장소 연결이 필요합니다.')
    subject=c.execute('SELECT id FROM public.subjects WHERE code=%s AND is_active',(body.subjectCode,)).fetchone()
    if not subject: raise ValueError('등록된 활성 과목 코드가 아닙니다.')
    unit=None
    if body.unitCode:
        unit=c.execute('SELECT id FROM public.learning_units WHERE subject_id=%s AND code=%s AND is_active',
                        (subject['id'],body.unitCode)).fetchone()
        if not unit: raise ValueError('과목에 속하는 활성 단원 코드가 아닙니다.')
    concepts=[]
    for code in body.conceptCodes:
        concept=c.execute('SELECT c.id,c.unit_id FROM public.concepts c JOIN public.learning_units u ON u.id=c.unit_id '
                          'WHERE c.code=%s AND c.is_active AND u.is_active AND u.subject_id=%s',
                          (code,subject['id'])).fetchone()
        # The first concept is PRIMARY, as in Mapper.ingest. Supporting
        # concepts may cross units, while remaining in the same subject.
        if not concept or (unit and not concepts and concept['unit_id']!=unit['id']):
            raise ValueError('문제의 과목·단원과 개념 코드가 일치하지 않습니다.')
        concepts.append(concept['id'])
    c.execute('SELECT pg_advisory_xact_lock(hashtextextended(%s,0))',('question-import:'+body.sourceKey,))
    q=c.execute('SELECT * FROM public.questions WHERE source_key=%s FOR UPDATE',(body.sourceKey,)).fetchone()
    if not q:
        q=c.execute('INSERT INTO public.questions(source_key,source_type,source_metadata,status,exam_source) '
                    'VALUES(%s,%s,%s,%s,%s) RETURNING *',
                     (body.sourceKey,body.sourceType,Jsonb(body.sourceMetadata),body.status,body.examSource)).fetchone()
    elif q['source_type']!=body.sourceType or q['source_metadata']!=body.sourceMetadata or q['exam_source']!=body.examSource:
        raise ValueError('기존 출처 정보와 다릅니다. 관리자 검토가 필요합니다.')
    payload=body.model_dump(mode='json')
    digest=payload_hash(payload)
    old=c.execute('SELECT * FROM public.question_versions WHERE question_id=%s AND version_no=%s',
                   (q['id'],body.version)).fetchone()
    if old:
        legacy_keys=('sourceKey','version','sourceType','sourceMetadata','subjectCode','unitCode','conceptCodes',
                     'format','prompt','choices','correctAnswer','explanation')
        legacy_digest=payload_hash({k:payload[k] for k in legacy_keys})
        legacy_unchanged=not old['import_payload'] and not (set(body.model_fields_set)-set(legacy_keys)) and old['payload_sha256']==legacy_digest
        if old['payload_sha256']!=digest and not legacy_unchanged:
            raise ValueError('같은 문항 버전에 다른 내용입니다. 새 버전으로 등록하세요.')
        if old['collection_provenance'] != inventory:
            raise ValueError('같은 버전의 수집 근거가 다릅니다. 새 버전이 필요합니다.')
        if mapping:
            Mapper(connection=c).ingest(payload, inventory)
            c.execute("UPDATE question_mapping.qm_server_outbox SET state='DONE',processed_at=now() WHERE question_version_id=%s",(str(old['id']),))
        return old['id']
    mode=inventory.get('contentMode','IMAGE_PRIMARY' if body.assets else 'TEXT')
    if mode not in {'TEXT','TEXT_WITH_IMAGE','IMAGE_PRIMARY'}:
        raise ValueError('지원하지 않는 contentMode입니다.')
    pending=inventory.get('textTranscriptionPending', '전사' in body.prompt and '대기' in body.prompt)
    # Source ACTIVE does not establish transcription completion or student delivery readiness.
    ready=mode=='TEXT' and not pending and not body.assets
    version=c.execute('INSERT INTO public.question_versions(question_id,version_no,subject_id,unit_id,format,prompt_text, '
                      'choices,answer_spec,explanation,payload_sha256,source_correct_rate,import_payload,collection_provenance,review, '
                      'correct_rate_source,correct_rate_source_url,ai_difficulty_estimate,type_code,type_name_raw,misconception_ids, '
                      'content_mode,text_transcription_pending,explanation_origin,delivery_ready) '
                      'VALUES('+','.join(['%s']*24)+') RETURNING id',
                      (q['id'],body.version,subject['id'],unit['id'] if unit else None,body.format,body.prompt,
                       Jsonb([ch.model_dump() for ch in body.choices]),Jsonb({'value':body.correctAnswer}),body.explanation,digest,
                       body.correctRate,Jsonb(payload),Jsonb(inventory),Jsonb(body.review.model_dump() if body.review else {}),
                       body.correctRateSource,body.correctRateSourceUrl,Jsonb(body.aiDifficultyEstimate) if body.aiDifficultyEstimate is not None else None,
                       body.typeCode,body.typeNameRaw,Jsonb(body.misconceptionIds),mode,pending,inventory.get('explanationOrigin'),ready)).fetchone()
    for concept in concepts:
        c.execute('INSERT INTO public.question_version_concepts(question_version_id,concept_id) VALUES(%s,%s)',
                  (version['id'],concept))
    if assets:
        assets.link(c,version['id'],body,inventory)
    latest=c.execute('SELECT max(version_no) AS n FROM public.question_versions WHERE question_id=%s',(q['id'],)).fetchone()['n']
    if body.version==latest:
        c.execute('UPDATE public.questions SET status=%s WHERE id=%s',(body.status,q['id']))
    if mapping:
        Mapper(connection=c).ingest(payload, inventory)
        c.execute("UPDATE question_mapping.qm_server_outbox SET state='DONE',processed_at=now() WHERE question_version_id=%s",(str(version['id']),))
    return version['id']


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file',type=Path,help='Private questions_v03_all_902.json, or another input array')
    parser.add_argument('--inventory',type=Path)
    parser.add_argument('--assets-root',type=Path)
    parser.add_argument('--manifest',type=Path)
    parser.add_argument('--storage-root',type=Path)
    parser.add_argument('--with-mapping',action='store_true',help='Ingest mapping candidates in the same DB transaction')
    parser.add_argument('--check-only',action='store_true',help='Validate JSON and all files without writing DB/storage')
    parser.add_argument('--local-admin',action='store_true',help='Use local postgres peer authentication when invoked with sudo')
    parser.add_argument('--database',default='study_rpg',help='Target database for --local-admin only')
    args=parser.parse_args()
    data=json.loads(args.file.read_text(encoding='utf-8'))
    if not isinstance(data,list) or not 1<=len(data)<=1000:
        raise ValueError('문항 1~1000개의 배열이 필요합니다.')
    bodies=[QuestionImport.model_validate(item) for item in data]
    if len({(b.sourceKey,b.version) for b in bodies})!=len(bodies):
        raise ValueError('입력 파일의 출처·버전이 중복되었습니다.')
    contexts={}
    if args.inventory:
        rows=json.loads(args.inventory.read_text('utf-8'))
        contexts={r['sourceKey']:r for r in rows}
        if len(contexts)!=len(rows) or set(contexts)!={b.sourceKey for b in bodies}:
            raise ValueError('inventory와 입력 문항 키가 정확히 일치해야 합니다.')
        for body in bodies:
            if contexts[body.sourceKey].get('question')!=body.model_dump(mode='json'):
                raise ValueError('inventory의 문항 스냅샷이 입력 파일과 다릅니다.')
    assets=None
    if any(b.assets for b in bodies):
        if not (args.assets_root and args.manifest and (args.storage_root or args.check_only)):
            parser.error('이미지 수집본에는 --assets-root --manifest --storage-root가 필요합니다.')
        manifest=json.loads(args.manifest.read_text('utf-8'))
        assets=QuestionAssets(args.assets_root,args.storage_root or args.assets_root,manifest)
        assets.verify_all()
        for body in bodies:
            for a in body.assets: assets.verify(a.file,a.sha256)
            for key in ['questionOriginal','explanationOriginal']:
                original=contexts.get(body.sourceKey,{}).get(key)
                if original: assets.verify(original['file'],original['sha256'])
    report={'status':'validated' if args.check_only else 'ok','questions':len(bodies),
            'sourceStatuses':dict(Counter(b.status for b in bodies)),
            'conceptLinks':sum(len(b.conceptCodes) for b in bodies),'verifiedFiles':len(assets.checked) if assets else 0,
            'mappingCandidatesOnly':args.with_mapping}
    if not args.check_only:
        connect=connect_db
        if args.local_admin:
            from collection_admin import Administrator
            connect=Administrator(args.database,True).connect
        with connect() as c,c.transaction():
            if not c.execute('SELECT rolsuper FROM pg_roles WHERE rolname=current_user').fetchone()['rolsuper']:
                raise ValueError('문항 등록은 postgres 관리자 연결로 실행하세요.')
            if assets:
                assets.register_all(c)
                previous=c.execute('SELECT inventory_sha256,manifest FROM public.question_collection_batches WHERE input_sha256=%s',
                                   (payload_hash(data),)).fetchone()
                if previous and (previous['inventory_sha256']!=payload_hash(contexts) or previous['manifest']!=manifest):
                    raise ValueError('같은 입력 묶음의 inventory/manifest가 다릅니다. 수집 근거를 확인하세요.')
                c.execute('INSERT INTO public.question_collection_batches(input_sha256,inventory_sha256,manifest) VALUES(%s,%s,%s) '
                          'ON CONFLICT(input_sha256) DO NOTHING',
                          (payload_hash(data),payload_hash(contexts),Jsonb(manifest)))
            for body in sorted(bodies,key=lambda b:(b.sourceKey,b.version)):
                import_question(c,body,inventory=contexts.get(body.sourceKey),assets=assets,mapping=args.with_mapping)
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':
    main()

