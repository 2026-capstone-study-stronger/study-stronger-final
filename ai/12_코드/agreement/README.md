# 세부 채점 일치도 (11/02)

교수님 중간 피드백 대응: A/B/C 일치도는 높게 나오는 게 당연 → 내부를 세부 기준으로 채점하고 그 일치도를 잰다.
`fine_agreement.py` 맨 위 설명에 층(L1~L6)·지표·10점 점수 정의·입력 형식이 있다.

```bash
python fine_agreement.py selftest
python fine_agreement.py compare ../run_eval/results/<폴더>/run1 variant        # AI vs 변형 정답 (요소·오개념 층은 사람 라벨 필요)
python fine_agreement.py compare ../run_eval/results/<폴더>/run1 ../run_eval/results/<폴더>/run2   # AI 두 번 실행
python fine_agreement.py template --cases P01_V4 P04_V2 … > 라벨_이름.json       # 사람 채점 양식
python fine_agreement.py compare 라벨_대경.json 라벨_승준.json 라벨_AI.json         # 사람–사람 기준선과 함께
```
사람 라벨·실제 학생 자료 결과는 GitHub에 올리지 않는다.
