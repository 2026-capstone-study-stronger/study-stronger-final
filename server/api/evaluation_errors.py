"""Public evaluation errors never include provider output or student content."""

FAILURE_MESSAGES = {
    'PROVIDER_ERROR': 'AI 제공자 호출에 실패했습니다. 다시 요청할 수 있습니다.',
    'LLM_OUTPUT_INVALID': 'AI 응답 형식을 확인하지 못했습니다. 다시 요청할 수 있습니다.',
    'UNREADABLE': '파일을 읽을 수 없습니다. 선명한 원본을 다시 제출하세요.',
    'NO_HANDWRITING': '학생이 쓴 내용을 찾지 못했습니다.',
    'NO_PROBLEM_CONTEXT': '문제의 조건과 질문이 모두 보이도록 다시 제출하세요.',
    'OFF_TOPIC': '학습 내용에 해당하는 문제와 풀이를 제출하세요.',
    'WORKER_RETRY_LIMIT': '작업 재시도 한도에 도달했습니다.',
    'WORKER_ERROR': 'AI 처리에 실패했습니다. 서버 작업 설정을 확인하세요.',
}
