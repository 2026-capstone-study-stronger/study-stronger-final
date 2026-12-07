"""Owned BKT state, durable source deduplication and short DB transactions.

Uses the pinned upstream learner-v0.3 math; all parameters come from migration 017.
No provider calls, difficulty estimates, rewards or public mastery-write API.
"""
import copy
import hashlib
import importlib.util
import json
import math
import sys
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from functools import lru_cache

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

from prototype_contracts import ContractError


@lru_cache
def engine():
    # Load under a private name: the AI adapter also imports a module named bkt.
    from worker_config import worker_settings
    path = worker_settings().repo / '12_코드/learner/bkt.py'
    if not path.is_file():
        from database import DatabaseConfigurationError
        raise DatabaseConfigurationError('check the integrated ai learner module or AI_REPO_PATH')
    spec = importlib.util.spec_from_file_location('server_learner_bkt_v03', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    if module.VERSION != 'learner-v0.3':
        raise ContractError('UNSUPPORTED_LEARNER_VERSION')
    return module


def installed(c):
    # Same opt-in-by-migration convention as learning_context.installed().
    return c.execute("SELECT to_regclass('public.learner_accounts') AS t").fetchone()['t'] is not None


def settings(c):
    row = c.execute('SELECT * FROM public.learner_model_settings WHERE singleton').fetchone()
    if not row or row['model_version'] != engine().VERSION:
        raise ContractError('LEARNER_SETTINGS_UNAVAILABLE')
    rows = c.execute('SELECT * FROM public.learner_concept_params ORDER BY concept_code').fetchall()
    params = {r['concept_code']: {'pInit': r['p_init'], 'pLearn': r['p_learn'], 'pSlip': r['p_slip'],
              'pGuess': r['p_guess'], 'difficultyOffset': r['difficulty_offset'], 'strategies': r['strategies']}
              for r in rows}
    if not params:
        raise ContractError('LEARNER_PARAMETERS_UNAVAILABLE')
    return row, (params, row['half_life_days'])


class PgStore:
    """get/save are called only inside locked_state; never across an AI request."""
    def __init__(self, c, owner):
        self.c, self.owner = c, owner

    def get(self):
        bkt = engine()
        state = bkt.LearnerState(str(self.owner))
        for r in self.c.execute('SELECT * FROM public.learner_concept_state WHERE owner_id=%s', (self.owner,)).fetchall():
            state.concepts[r['concept_code']] = bkt.ConceptState(p=r['mastery'], n=r['observations'],
                updatedAt=r['observed_at'].timestamp(), slips=r['slips'], source=r['source'])
        state.priors = {r['course_code']: r['payload'] for r in self.c.execute(
            'SELECT * FROM public.learner_priors WHERE owner_id=%s', (self.owner,)).fetchall()}
        state.misconceptions = [{'id': r['misconception_id'], 'conceptCode': r['concept_code'],
            'at': r['created_at'].timestamp(), 'strategy': r['strategy'], 'outcome': r['outcome'],
            'visualMissing': r['visual_missing'], 'eventId': str(r['id'])} for r in self.c.execute(
            'SELECT * FROM public.learner_misconception_events WHERE owner_id=%s ORDER BY created_at,id', (self.owner,)).fetchall()]
        state.seenEvaluations = [str(r['source_id']) for r in self.c.execute(
            "SELECT source_id,max(applied_at) AS at FROM public.learner_observation_events WHERE owner_id=%s "
            "AND source_kind='EVALUATION' GROUP BY source_id ORDER BY at DESC LIMIT 500", (self.owner,)).fetchall()]
        self.before = copy.deepcopy(state.to_json())
        return state

    def save(self, state):
        c, owner = self.c, self.owner
        if state.learnerId != str(owner):
            raise ContractError('LEARNER_OWNER_MISMATCH')
        for code, value in state.concepts.items():
            if self.before['concepts'].get(code) == asdict(value):
                continue
            c.execute('INSERT INTO public.learner_concept_state(owner_id,concept_code,mastery,observations,slips,source,observed_at) '
                'VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_id,concept_code) DO UPDATE SET mastery=excluded.mastery,'
                'observations=excluded.observations,slips=excluded.slips,source=excluded.source,observed_at=excluded.observed_at',
                (owner, code, value.p, value.n, value.slips, value.source, datetime.fromtimestamp(value.updatedAt, timezone.utc)))
        removed = set(self.before['concepts']) - set(state.concepts)
        if removed:
            c.execute('DELETE FROM public.learner_concept_state WHERE owner_id=%s AND observations=0 AND concept_code=ANY(%s)',
                      (owner, sorted(removed)))
        for course, value in state.priors.items():
            if self.before['priors'].get(course) != value:
                c.execute('INSERT INTO public.learner_priors(owner_id,course_code,payload) VALUES(%s,%s,%s) '
                    'ON CONFLICT(owner_id,course_code) DO UPDATE SET payload=excluded.payload', (owner, course, Jsonb(value)))
        removed = set(self.before['priors']) - set(state.priors)
        if removed:
            c.execute('DELETE FROM public.learner_priors WHERE owner_id=%s AND course_code=ANY(%s)', (owner, sorted(removed)))
        for m in state.misconceptions:
            if m.get('eventId') and m.get('outcome') is not None:
                c.execute('UPDATE public.learner_misconception_events SET outcome=%s WHERE owner_id=%s AND id=%s '
                          'AND outcome IS NULL', (m['outcome'], owner, m['eventId']))


@contextmanager
def locked_state(c, owner):
    with c.transaction():
        c.execute('INSERT INTO public.learner_accounts(owner_id) VALUES(%s) ON CONFLICT DO NOTHING', (owner,))
        account = c.execute('SELECT * FROM public.learner_accounts WHERE owner_id=%s FOR UPDATE', (owner,)).fetchone()
        store = PgStore(c, owner)
        state = store.get()
        config, params = settings(c)
        now = c.execute('SELECT clock_timestamp() AS n').fetchone()['n']
        user = c.execute('SELECT math_grade,math_grade_scale,math_exam_type,math_exam_date FROM public.users WHERE id=%s', (owner,)).fetchone()
        profile = jsonable_encoder({'mathGrade':user['math_grade'],'mathGradeScale':user['math_grade_scale'],
                                    'mathExamType':user['math_exam_type'],'mathExamDate':user['math_exam_date']})
        fingerprint = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
        if fingerprint != account['profile_fingerprint']:
            engine().set_prior_from_profile(state, profile, now=now.timestamp(), params=params, priors=config['priors'])
        yield state, config, params, now
        store.save(state)
        c.execute('UPDATE public.learner_accounts SET profile_fingerprint=%s,revision=revision+1,updated_at=%s WHERE owner_id=%s',
                  (fingerprint, now, owner))


def sync_profile(c, owner):
    if installed(c):
        with locked_state(c, owner):
            pass


def _apply(c, owner, state, config, params, now, *, kind, source_id, activity, observations,
           answer_format=None, evidence=None, difficulty=None, n_choices=None, difficulty_concept=None):
    """Persist evidence; upstream bkt.observe is the only mastery calculation."""
    done = []
    difficulty = difficulty or {}
    source_type = {'ARTIFACT':'SUBMISSION','RECALL':'RECALL','REVIEW':'REVIEW','QUESTION_BANK':'BANK'}[activity]
    fmt = {'OX':'TRUE_FALSE','CHOICE':'MULTIPLE_CHOICE','DESCRIPTIVE':'ESSAY'}.get(answer_format, answer_format)
    if activity == 'ARTIFACT':
        fmt = 'SUBMISSION'
    for code, value, slip in observations:
        if code not in params[0] or c.execute('SELECT id FROM public.learner_observation_events '
            'WHERE owner_id=%s AND source_kind=%s AND source_id=%s AND concept_code=%s', (owner, kind, source_id, code)).fetchone():
            continue
        before = copy.deepcopy(state.concepts.get(code))
        p_before, _ = engine().mastery(state, code, now.timestamp(), params)
        item_difficulty = difficulty if difficulty_concept is None or code==difficulty_concept else {}
        record = {'sourceType':source_type, 'sourceId':str(source_id), 'conceptCode':code, 'format':fmt,
                  'nChoices':n_choices, 'value':value, 'rate':item_difficulty.get('rate'),
                  'rateBasis':item_difficulty.get('basis'), 'learn':True}
        log = []
        if not engine().observe(state, [record], now=now.timestamp(), params=params, log=log):
            continue
        state.concepts[code].slips += int(slip)
        for m in state.misconceptions:
            if m['conceptCode'] == code and m.get('outcome') is None:
                m['outcome'] = 'IMPROVED' if value == 1 else 'PARTIAL' if value > 0 else 'NOT_YET'
        source_ids = {key: source_id if kind == typ else None for key, typ in (
            ('evaluation_id','EVALUATION'),('recall_answer_id','RECALL_ANSWER'),('assessment_item_id','ASSESSMENT_ITEM'))}
        effective = {**params[0][code], 'pGuess':log[0]['pGuess'], 'pSlip':log[0]['pSlip'],
                     'halfLifeDays':params[1], 'baseParameters':params[0][code], 'record':log[0]}
        fields = dict(owner_id=owner,source_kind=kind,source_id=source_id,activity=activity,concept_code=code,
            observation=value,answer_format=answer_format,mastery_before=p_before,mastery_after=state.concepts[code].p,
            state_before=Jsonb(asdict(before) if before else {}),model_version=config['model_version'],
            params_version=config['params_version'],parameters=Jsonb(effective),evidence=Jsonb(jsonable_encoder(evidence or {})),
            applied_at=now,source_type=source_type,difficulty_value=item_difficulty.get('value'),difficulty_basis=item_difficulty.get('basis'),
            difficulty_rate=item_difficulty.get('rate'),n_choices=n_choices,learn=True,**source_ids)
        c.execute('INSERT INTO public.learner_observation_events (' + ','.join(fields) + ') VALUES (' +
                  ','.join('%(' + key + ')s' for key in fields) + ')', fields)
        done.append(code)
    return done


def difficulty_context(correct_rate=None, estimate=None):
    """Provenance gate only; rate conversion and all weighting belong to bkt.py."""
    actual = correct_rate
    if actual is not None and (isinstance(actual,bool) or not isinstance(actual,(int,float,Decimal)) or
                               not math.isfinite(actual) or not 0 <= actual <= 1):
        actual = None
    if actual is not None:
        actual = float(actual)
    estimated = {'value':estimate['value']} if (isinstance(estimate,dict) and estimate.get('basis') == 'AI_ESTIMATE'
                and estimate.get('value') in ('EASY','MEDIUM','HARD')) else None
    # A model cannot declare its own output to be a measured REAL rate.
    rate,basis = engine().resolve_rate(actual, estimated)
    return {'rate':rate,'basis':basis,'value':estimated.get('value') if estimated else None,
            'correctRate':actual}


def feedback_snapshot(c, owner, evaluation_id=None):
    """Read a coherent state, then release every DB lock before calling AI.

    The adapter's optional get/save interface is a private snapshot: saving the
    generated feedback must never overwrite concurrent practice/profile updates.
    """
    if not installed(c):
        return None, None
    with locked_state(c, owner) as (state, config, params, now):
        if evaluation_id is not None:
            state.seenEvaluations.append(str(evaluation_id))
        snapshot = copy.deepcopy(state)

    class SnapshotStore:
        def get(self, learner_id):
            if str(learner_id) != str(owner):
                raise ContractError('LEARNER_OWNER_MISMATCH')
            return copy.deepcopy(snapshot)

        def save(self, value):
            pass  # Misconception events are saved with the validated feedback.

    return SnapshotStore(), params


def record_feedback(c, owner, feedback_id, payload):
    ctx = payload.get('personalization')
    if not installed(c) or payload.get('needsReview') or not ctx:
        return
    code = (payload.get('conceptCard') or {}).get('conceptCode') or ctx.get('conceptCode')
    with locked_state(c, owner) as (state, config, params, now):
        if code not in params[0]:
            return
        for mid in dict.fromkeys(engine()._diagnosed_ids(payload)):
            c.execute('INSERT INTO public.learner_misconception_events(owner_id,feedback_id,misconception_id,concept_code,'
                'strategy,visual_missing) VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(owner_id,feedback_id,misconception_id) DO NOTHING',
                (owner,feedback_id,mid,code,ctx['strategy'],bool(ctx.get('visualMissing'))))


def observe_evaluation(c, owner, evaluation_id):
    if not installed(c):
        return []
    row = c.execute('SELECT * FROM public.evaluation_results WHERE owner_id=%s AND id=%s', (owner, evaluation_id)).fetchone()
    if not row:
        raise ContractError('LEARNER_EVALUATION_NOT_OWNED')
    payload = row['api_payload'] or {}
    ev = payload.get('evaluation') or {}
    if (payload.get('status') != 'COMPLETED' or row['status'] not in ('ASSESSED','VALID') or ev.get('needsReview') or ev.get('resultStatus') != 'VALID'):
        return []
    levels = {x['criterionId']: x.get('level') for x in ev.get('criteria', [])}
    obs = {}
    main = ev.get('mainConceptId')
    if main and levels.get('CONCEPT_UNDERSTANDING') in engine().LEVEL_OBS:
        obs[main] = engine().LEVEL_OBS[levels['CONCEPT_UNDERSTANDING']]
    slip = False
    for error in ev.get('errors', []):
        if error.get('type') == 'CONCEPT_ERROR' and error.get('conceptId'):
            obs[error['conceptId']] = 0.0
        slip |= error.get('type') == 'CALCULATION_ERROR'
    with locked_state(c, owner) as (state, config, params, now):
        return _apply(c, owner, state, config, params, now, kind='EVALUATION', source_id=evaluation_id, activity='ARTIFACT',
            observations=[(code, value, slip and code == main) for code, value in obs.items()],
            difficulty=difficulty_context(estimate=ev.get('difficulty')),difficulty_concept=main,
            evidence={'criterion': 'CONCEPT_UNDERSTANDING', 'submissionId': row['submission_id'], 'itemIndex': row.get('item_index')})


def recall_format(question_type, rubric):
    value = rubric.get('answerFormat', question_type)
    return {'OX':'OX','TRUE_FALSE':'OX','CHOICE':'CHOICE','MULTIPLE_CHOICE':'CHOICE',
            'SHORT':'SHORT_ANSWER','SHORT_ANSWER':'SHORT_ANSWER','DESCRIPTIVE':'DESCRIPTIVE',
            'ESSAY':'DESCRIPTIVE','CONCEPT_EXPLANATION':'DESCRIPTIVE','SOLUTION_STRATEGY':'DESCRIPTIVE'}.get(value, 'DESCRIPTIVE')


def observe_recall(c, owner, recall_id):
    if not installed(c):
        return []
    parent = c.execute('SELECT status,grading_status FROM public.recall_attempts WHERE owner_id=%s AND id=%s', (owner, recall_id)).fetchone()
    if not parent or (parent['status'], parent['grading_status']) != ('EVALUATED','COMPLETED'):
        return []
    rows = c.execute('SELECT a.id,a.verdict,x.question_type,x.rubric,x.result,pc.code FROM public.recall_answers a '
        'JOIN public.recall_question_contexts x ON x.owner_id=a.owner_id AND x.recall_id=a.recall_id AND x.question_no=a.question_no '
        'JOIN public.concepts pc ON pc.id=a.concept_id WHERE a.owner_id=%s AND a.recall_id=%s ORDER BY a.question_no', (owner, recall_id)).fetchall()
    done = []
    with locked_state(c, owner) as (state, config, params, now):
        for row in rows:
            verdict = row['verdict']
            if verdict not in ('CORRECT','PARTIAL','INCORRECT') or (row['result'] or {}).get('needsReview') or (row['result'] or {}).get('bktEligible') is False:
                continue
            value = 1.0 if verdict == 'CORRECT' else float(row['rubric']['partialCredit']) if verdict == 'PARTIAL' else 0.0
            done += _apply(c, owner, state, config, params, now, kind='RECALL_ANSWER', source_id=row['id'], activity='RECALL',
                observations=[(row['code'], value, False)], answer_format=recall_format(row['question_type'], row['rubric']),
                n_choices=row['rubric'].get('nChoices'),
                evidence={'recallId': recall_id, 'verdict': verdict, 'partialCredit': row['rubric'].get('partialCredit')})
    return done


@lru_cache
def evidence_holds():
    """Unresolved answer/image findings are not learning evidence or corrected keys."""
    from pathlib import Path
    return json.loads((Path(__file__).parent/'data/bkt_evidence_holds_20261116.json').read_text())


def evidence_eligibility(source_key):
    config=evidence_holds()
    hold=config['items'].get(source_key)
    return ({'bktEligible':False,'reason':hold['reason'],'reviewVersion':config['version'],
             'reviewEvidence':config['evidence']} if hold else {'bktEligible':True})


def capture_assessment_context(c, owner, item_id):
    if not installed(c) or c.execute('SELECT item_id FROM public.learner_assessment_contexts WHERE owner_id=%s AND item_id=%s', (owner,item_id)).fetchone():
        return
    item = c.execute('SELECT i.*,q.source_key,v.version_no,v.format,v.choices,v.source_correct_rate,v.import_payload FROM public.assessment_items i '
        'JOIN public.question_versions v ON v.id=i.question_version_id JOIN public.questions q ON q.id=i.question_id '
        'WHERE i.owner_id=%s AND i.id=%s', (owner,item_id)).fetchone()
    if not item:
        raise ContractError('LEARNER_ITEM_NOT_OWNED')
    review = c.execute('SELECT requirements_snapshot FROM public.review_item_contexts WHERE owner_id=%s AND item_id=%s', (owner,item_id)).fetchone()
    requirements = review['requirements_snapshot'] if review else None
    if requirements is None:
        scope = c.execute('SELECT id FROM question_mapping.review_scopes WHERE question_version_id=%s', (item['question_version_id'],)).fetchone()
        if scope:
            requirements = c.execute('SELECT x.concept_code,x.role,mc.namespace FROM question_mapping.review_scope_concepts x '
                'JOIN question_mapping.qm_concepts mc ON mc.code=x.concept_code WHERE x.scope_id=%s ORDER BY x.concept_code', (scope['id'],)).fetchall()
    if requirements:
        mappings = c.execute('SELECT cc.concept_code,cc.role,cc.status,cc.reviewed_by FROM question_mapping.qm_jobs j '
            'JOIN question_mapping.qm_question_concepts cc ON cc.job_id=j.id WHERE j.source_key=%s AND j.version=%s',
            (item['source_key'],item['version_no'])).fetchall()
        confirmed = {r['concept_code']:r for r in mappings if r['status']=='CONFIRMED' and r['reviewed_by']}
        valid_scope = (not any(r['status']=='CANDIDATE' for r in mappings) and
                       set(confirmed)=={r['concept_code'] for r in requirements} and
                       all((r['role']=='PRIMARY')==(confirmed[r['concept_code']]['role']=='PRIMARY') for r in requirements))
        if not valid_scope:
            requirements = None
    if requirements:
        primary = [r['concept_code'] for r in requirements if r['role']=='PRIMARY' and r.get('namespace','SERVICE')=='SERVICE']
        required = [r['concept_code'] for r in requirements if r['role'] in ('PRIMARY','REQUIRED') and r.get('namespace','SERVICE')=='SERVICE']
        complete = 'COMPLETE'
    else:
        mappings = c.execute("SELECT cc.concept_code FROM question_mapping.qm_jobs j JOIN question_mapping.qm_question_concepts cc ON cc.job_id=j.id "
            "WHERE j.source_key=%s AND j.version=%s AND cc.role='PRIMARY' AND cc.status='CONFIRMED' AND cc.reviewed_by IS NOT NULL",
            (item['source_key'],item['version_no'])).fetchall()
        primary, required, complete = [r['concept_code'] for r in mappings], [], 'UNKNOWN'
        if not primary:
            declared = c.execute('SELECT pc.code FROM public.question_version_concepts x JOIN public.concepts pc ON pc.id=x.concept_id '
                                 'WHERE x.question_version_id=%s', (item['question_version_id'],)).fetchall()
            primary = [declared[0]['code']] if len(declared)==1 else []
    estimate = (item.get('import_payload') or {}).get('difficulty')
    difficulty = difficulty_context(item['source_correct_rate'],estimate)
    choices = len(item['choices'] or []) if item['format']=='CHOICE' else None
    c.execute('INSERT INTO public.learner_assessment_contexts(owner_id,item_id,primary_concept,required_concept_sets,'
        'completeness,provenance,difficulty_snapshot,answer_format,n_choices) VALUES(' + ','.join(['%s']*9) + ')',
        (owner,item_id,primary[0] if len(primary)==1 else None,Jsonb([required] if required else []),complete,
         Jsonb({'questionVersionId':str(item['question_version_id']),'mapping':'REVIEWED_SCOPE' if requirements else 'PRIMARY_OR_SINGLE_DECLARED',
                **evidence_eligibility(item['source_key'])}),
         Jsonb(difficulty),'CHOICE' if item['format']=='CHOICE' else 'SHORT_ANSWER',choices))


def observe_assessment_run(c, owner, run_id):
    if not installed(c):
        return []
    run = c.execute('SELECT * FROM public.assessment_runs WHERE owner_id=%s AND id=%s', (owner,run_id)).fetchone()
    if not run or run['status'] != 'COMPLETED':
        return []
    rows = c.execute('SELECT i.*,v.format,q.source_key FROM public.assessment_items i JOIN public.question_versions v ON v.id=i.question_version_id '
                     'JOIN public.questions q ON q.id=i.question_id '
                     'WHERE i.owner_id=%s AND i.run_id=%s ORDER BY i.position_no', (owner,run_id)).fetchall()
    done = []
    with locked_state(c,owner) as (state,config,params,now):
        for row in rows:
            if row['is_correct'] is None:
                continue
            ctx = c.execute('SELECT * FROM public.learner_assessment_contexts WHERE owner_id=%s AND item_id=%s', (owner,row['id'])).fetchone()
            if not evidence_eligibility(row['source_key'])['bktEligible'] or (ctx and ctx['provenance'].get('bktEligible') is False):
                continue
            if not ctx:  # A pre-deployment run has no reliable issuance snapshot; never infer it at grading.
                continue
            codes = [ctx['primary_concept']] if ctx['primary_concept'] else []
            sets = [set(x) for x in ctx['required_concept_sets'] if x]
            if row['is_correct'] and ctx['completeness']=='COMPLETE' and sets:
                codes += sorted(set.intersection(*sets)-set(codes))
            done += _apply(c,owner,state,config,params,now,kind='ASSESSMENT_ITEM',source_id=row['id'],
                activity='REVIEW' if run.get('purpose')=='REVIEW' or run.get('review_task_id') or run.get('source_submission_id') else 'QUESTION_BANK',
                observations=[(code,float(row['is_correct']),False) for code in codes],
                answer_format=ctx['answer_format'],n_choices=ctx['n_choices'],difficulty=ctx['difficulty_snapshot'],
                evidence={'runId':run_id,'questionVersionId':row['question_version_id'],'context':ctx['provenance']})
    return done
