#!/bin/bash
# 사용법: ./run.sh prepare | pilot --n 30 | submit --cap 18 | status | retry --cap 18 | report
cd "$(dirname "$0")"
if [ -z "$OPENAI_API_KEY" ] && [ "$1" != "prepare" ] && [ "$1" != "report" ]; then
  read -s -p "OpenAI API 키를 붙여 넣고 Enter (화면에 안 보입니다): " OPENAI_API_KEY; echo
  export OPENAI_API_KEY
fi
python3 classify_openai.py "$@"
