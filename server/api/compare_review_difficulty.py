"""Aggregate comparison; optional real DB reads are explicitly read-only.

Always includes labelled synthetic boundary/weight examples. No Rating/EXP writes.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from database import connect_db
from review_difficulty import difficulty_snapshot

PARAMETERS={'lambda':.5,'easyMinimum':.7,'mediumMinimum':.3,'manualPriority':True,
            'purpose':'TEMPORARY_REVIEW_HEURISTIC_NOT_IRT','sourcePopulationCalibrated':False}


def fixture_rows():
    rows=[]
    for format,k in (('CHOICE',2),('CHOICE',4),('CHOICE',5),('INTEGER',0)):
        for rate in (0,.1,.2,.29999,.3,.5,.7,.73333,.8,.9,1,None):
            rows.append({'format':format,'choices':[{'id':str(i),'text':f'Synthetic {i}'} for i in range(k)],
                         'source_correct_rate':rate,'correct_rate_source':'synthetic fixture',
                         'correct_rate_source_url':'https://example.invalid/fixture'})
    return rows


def distribution(rows,parameters):
    values=Counter(difficulty_snapshot(r,{'id':'comparison-only','parameters':parameters})['difficulty'] for r in rows)
    return [values[k] for k in ('EASY','MEDIUM','HARD','UNKNOWN')]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',action='store_true')
    parser.add_argument('--output',type=Path,default=Path('docs/REVIEW_DIFFICULTY_COMPARISON.md'))
    args=parser.parse_args()
    fixtures=fixture_rows();groups=[('테스트용 예시 48개 (실제 기출·응시 통계 아님)',fixtures)]
    if args.database:
        with connect_db() as c,c.transaction():
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            rows=c.execute('SELECT v.format,v.choices,v.source_correct_rate,v.correct_rate_source,v.correct_rate_source_url '
                           'FROM public.question_versions v WHERE v.version_no=(SELECT max(v2.version_no) '
                           'FROM public.question_versions v2 WHERE v2.question_id=v.question_id)').fetchall()
        groups.insert(0,(f'실제 DB 최신 문항 {len(rows)}개, 공개/준비 여부와 무관한 메타데이터 집계',rows))
    lines=['# 복습 추천 난이도 비교','',
           '임시 휴리스틱의 수치 비교다. 실제 실력·IRT·응시 집단/출처 보정 결과가 아니다.',
           '보기 수는 각 문항의 유효 보기에서 계산한다. 주관식은 원본 정답률을 유지하고 결측은 UNKNOWN이다.',
           '아래 변경은 비교 계산에만 사용하며 DB 정책·Rating·EXP를 바꾸지 않았다.','']
    for name,rows in groups:
        lines+=['## '+name,'', '| λ | EASY 하한 | MEDIUM 하한 | EASY | MEDIUM | HARD | UNKNOWN |',
                '|---:|---:|---:|---:|---:|---:|---:|']
        for weight,easy,medium in ((0,.7,.3),(.5,.7,.3),(1,.7,.3),(.5,.75,.25)):
            p={**PARAMETERS,'lambda':weight,'easyMinimum':easy,'mediumMinimum':medium}
            counts=distribution(rows,p)
            lines.append('| '+' | '.join(map(str,[weight,easy,medium,*counts]))+' |')
        missing=sum(r['source_correct_rate'] is None for r in rows)
        lines+=['',f'원본 정답률 결측: {missing}/{len(rows)}개. UNKNOWN은 보기 수·출처·범위 검증 실패도 포함한다.','']
    lines+=['## 5지선다 p=0.70 예시','',
            '| λ | 원본 p | 우연 정답 보정 p_chance | 선택용 p_effective | 구간 |',
            '|---:|---:|---:|---:|---|']
    example=next(r for r in fixtures if r['format']=='CHOICE' and len(r['choices'])==5 and r['source_correct_rate']==.7)
    for weight in (0,.5,1):
        d=difficulty_snapshot(example,{'id':'example-only','parameters':{**PARAMETERS,'lambda':weight}})
        lines.append(f'| {weight} | .70 | {d["chanceCorrectedRate"]:.4f} | {d["effectiveCorrectRate"]:.4f} | {d["difficulty"]} |')
    lines+=['','초기 λ=0.5와 EASY≥0.70 / MEDIUM≥0.30은 임시 설정이다. 낮은 값이 더 어렵다.',
            'p≤1/k는 AT_OR_BELOW_CHANCE, 미검증 출처는 SOURCE_RELIABILITY_UNVERIFIED로 표시한다.',
            '검수된 수동 난이도가 있으면 그 근거를 보존해 우선 사용한다. AI 추정만으로 구간을 확정하지 않는다.','']
    args.output.write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({'output':str(args.output),'groups':[{ 'label':name,'count':len(rows)} for name,rows in groups]},ensure_ascii=False))


if __name__=='__main__':main()
