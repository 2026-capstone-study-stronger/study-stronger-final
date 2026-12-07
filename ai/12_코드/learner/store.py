"""학생 상태 저장소. 로컬 시험은 JSON 파일, 서버는 같은 인터페이스(get/save/delete)로 DB를 쓴다 (server_proposal.sql)."""
import json
from pathlib import Path

from bkt import LearnerState


class JsonStore:
    def __init__(self, folder):
        self.dir = Path(folder)
        self.dir.mkdir(parents=True, exist_ok=True)

    def get(self, learner_id) -> LearnerState:
        p = self.dir / f"{learner_id}.json"
        return LearnerState.from_json(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else LearnerState(learner_id)

    def save(self, state: LearnerState):
        (self.dir / f"{state.learnerId}.json").write_text(json.dumps(state.to_json(), ensure_ascii=False, indent=1), encoding="utf-8")

    def delete(self, learner_id):                      # 계정 삭제 시 학습 기록도 삭제
        (self.dir / f"{learner_id}.json").unlink(missing_ok=True)
