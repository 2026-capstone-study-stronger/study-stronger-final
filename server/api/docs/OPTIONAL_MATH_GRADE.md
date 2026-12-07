# 선택 입력 수학 성적

2026-11-16 변경: 내신(SCHOOL), 모의고사(MOCK), 수능(CSAT)의 최신 성적을 각각 저장한다. 성적은 선택 입력이며 원래 5·9등급체계를 보존한다. 새 UI는 `mathGrades`를 사용한다.

화면·요청·응답·삭제·기존 형식 호환·DB 적용 절차는 [UI/API 인계](MATH_GRADES_UI_API_HANDOFF.md)를 따른다. DB 변경은 `sql/20261116_separate_math_grades.sql`이며 기존 선택 성적 015가 있는 DB도 지원한다.
