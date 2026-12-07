import json
d=json.load(open('평가요소표_미적분1_v0.json',encoding='utf-8'))
ns={}; exec(open('build_table.py',encoding='utf-8').read().split('# (개념코드')[0], ns); STD=ns['STD']
out=[];A=out.append
A("## 2. 표 (17개 개념 전체)\n")
for i,r in enumerate(d['rows'],1):
    A(f"### {i}. {r['concept_name']} (`{r['concept_code'].replace('MATH-2022-','')}`)\n")
    A("성취기준: " + " / ".join(f"[{s}] {STD[s.replace('12미적Ⅰ-','')]}" for s in r['standards']) + "\n")
    A("| 평가 요소 | 핵심 근거 |"); A("|---|---|")
    for e in r['elements']:
        A(f"| {e.lstrip('★ ').strip()} | {'★' if e.startswith('★') else ''} |")
    A("")
    A(f"- 보조 개념일 때 확인: {r['as_sub_concept_check']}")
    A(f"- 이 개념에서 생략 허용: {r['allowed_omission']}")
    A(f"- 교육과정 밖·이전 방법: {r['outside_method']}")
    A(f"- 흔한 오류 → 판정: {r['common_error']}\n")
open('/home/claude/w5/docs/_table_rows.md','w',encoding='utf-8').write("\n".join(out))
