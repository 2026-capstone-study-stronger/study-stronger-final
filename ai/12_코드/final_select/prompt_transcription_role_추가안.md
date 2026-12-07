# 전사 프롬프트 추가안 — 블록 역할(role) 표시 (v0 → v0.1, 10/23 초안)

협의 안건 ⑯(오답 정리 제출)을 위한 추가. **API를 받은 뒤(10/27~) 실제 사진으로 시험하고 확정**한다.
기존 `02_프롬프트/prompt_transcription_v0.md`는 그대로 두고, 확정되면 v0.1로 합친다.

## 1. 바꾸는 규칙

**기존 규칙 5 (수정)**
> ~~지운 흔적(줄로 그은 부분)은 옮기지 않는다.~~
> 줄로 그어 지운 부분은 내용을 옮기되 블록 앞에 `[줄 그어 지움]`을 붙인다. 읽을 수 없으면 `[줄 그어 지움: 판독 불가]`.

이유: 지운 처음 풀이가 있어야 "스스로 찾아 고친 점"을 피드백할 수 있고, 지운 흔적 자체가 "고친 풀이"를 알아보는 단서다.

**새 규칙 9 (추가)**
> 9. student_blocks의 각 블록에 role을 붙인다. 채점하지 말고 보이는 단서로만 판단한다.
>    - ATTEMPT: 학생이 처음 쓴 풀이 (기본값)
>    - SELF_MARK: 학생이 자기 풀이에 한 채점 표시 (✗, ○, 빗금, "오답", "정답", 점수)
>    - CORRECTION: 채점 표시 뒤에 다시 쓴 풀이
>    role_evidence에 판단 단서를 짧게 적는다. 단서 예: 펜 색이 다름(연필 풀이 위 빨간·파란 펜), ✗ 표시 바로 아래나 옆 여백, 화살표로 이어짐, "다시", "고친 풀이", "→ 이렇게" 같은 글씨, 줄 그어 지운 풀이 다음에 쓴 풀이.
>    단서가 없으면 ATTEMPT로 두고 role_evidence는 빈 문자열로 둔다. 확실하지 않은데 CORRECTION으로 표시하지 않는다.

## 2. 바뀌는 출력

```json
"student_blocks": [
  {"block_id": "p1-b3", "page": 1, "content": "[줄 그어 지움] $x=3$에서 극대 …", "low_confidence": false,
   "role": "ATTEMPT", "role_evidence": ""},
  {"block_id": "p1-b4", "page": 1, "content": "[풀이 옆에 빨간 펜으로 ✗ 표시]", "low_confidence": false,
   "role": "SELF_MARK", "role_evidence": "빨간 펜 ✗"},
  {"block_id": "p1-b5", "page": 1, "content": "다시)\n$x=-1$ 앞뒤로 …\n$k=5$", "low_confidence": false,
   "role": "CORRECTION", "role_evidence": "빨간 펜, ✗ 표시 아래에 '다시'라고 쓰고 다시 풂"}
]
```

- `role`, `role_evidence`는 새 필드다. 스키마 01(`studentBlocks`)에는 **협의 ⑯ 확정 후** 선택 필드로 추가한다 (승준 님과 DB `transcription_blocks` 컬럼 함께 결정).
- 필드가 없는 예전 전사도 `final_select.py`는 그대로 처리한다 (모두 ATTEMPT로 보고, 답이 여러 개면 학생에게 묻기).

## 3. 평가 프롬프트(v0.4)에 들어갈 규칙 (초안)

> 학생 블록의 eval_role이
> - FINAL: 채점 대상이다.
> - BEFORE_CORRECTION: 고치기 전 풀이다. 채점하지 않는다. 피드백 strengths에 "스스로 찾아 고친 점"을 쓰는 데만 쓴다.
> - SELF_MARK: 학생의 채점 표시다. 채점에 쓰지 않는다. 학생 표시가 실제 정오와 다르면 피드백에 짧게 알려 준다.
> needs_confirm=true이면 uncertainty에 "최종 풀이 확인 필요"를 적는다.
> 처음 풀이에서 틀린 개념은 고쳤더라도 concepts에 needs_review=true로 남긴다 (복습 예약용).
