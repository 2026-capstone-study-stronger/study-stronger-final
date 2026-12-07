import argparse
import json
from pathlib import Path
from .core import Mapper, MappingError

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data/curriculum_mapping"
CURRICULUM = ROOT / "data/curriculum_2022/curriculum.json"


def read(path):
    return json.loads(Path(path).read_text("utf-8"))


def main():
    parser = argparse.ArgumentParser(description="문항→개념→성취기준/학습가이드 연결")
    parser.add_argument("--db", default="mapping.sqlite", help="SQLite 경로 또는 PostgreSQL URL")
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("init", "summary"):
        sub.add_parser(command)
    p = sub.add_parser("ingest"); p.add_argument("file"); p.add_argument("--inventory")
    p = sub.add_parser("references"); p.add_argument("source_key"); p.add_argument("--version", type=int); p.add_argument("--include-candidates", action="store_true")
    p = sub.add_parser("model-request"); p.add_argument("job_id")
    p = sub.add_parser("model-proposal"); p.add_argument("job_id"); p.add_argument("file")
    p = sub.add_parser("review-question"); p.add_argument("job_id"); p.add_argument("concept_code"); p.add_argument("decision", choices=["approve", "reject"])
    p.add_argument("--reviewer", required=True); p.add_argument("--note", required=True)
    p = sub.add_parser("propose-reference"); p.add_argument("concept_code"); p.add_argument("knowledge_id"); p.add_argument("--note", required=True)
    p = sub.add_parser("review-reference"); p.add_argument("concept_code"); p.add_argument("knowledge_id"); p.add_argument("decision", choices=["approve", "reject"])
    p.add_argument("--reviewer", required=True); p.add_argument("--note", required=True)
    p = sub.add_parser("find"); p.add_argument("--concept"); p.add_argument("--standard"); p.add_argument("--include-candidates", action="store_true")
    args = parser.parse_args()
    mapper = Mapper(args.db)
    try:
        if args.command in {"init"}:
            result = mapper.initialize(read(CURRICULUM), read(DATA / "legacy_concepts.json"), read(DATA / "reference_bridge_proposals.json"))
        if args.command in {"ingest"}:
            rows = read(args.file)
            if not isinstance(rows, list):
                rows = [rows]
            inventory = read(args.inventory) if args.command == "ingest" and args.inventory else []
            contexts = {r["sourceKey"]: r for r in inventory}
            results = [mapper.ingest(q, contexts.get(q["sourceKey"])) for q in rows]
            result = {"processed": len(results), "reused": sum(r["reused"] for r in results), "summary": mapper.summary()}
        elif args.command == "summary":
            result = mapper.summary()
        elif args.command == "references":
            result = mapper.references(args.source_key, args.version, args.include_candidates)
        elif args.command == "model-request":
            result = mapper.model_request(args.job_id)
        elif args.command == "model-proposal":
            mapper.submit_model_proposal(args.job_id, read(args.file)); result = mapper.job(args.job_id)
        elif args.command == "review-question":
            mapper.review_question(args.job_id, args.concept_code, args.decision, args.reviewer, args.note); result = mapper.job(args.job_id)
        elif args.command == "propose-reference":
            mapper.propose_reference(args.concept_code, args.knowledge_id, args.note); result = {"status": "candidate_proposed"}
        elif args.command == "review-reference":
            mapper.review_reference(args.concept_code, args.knowledge_id, args.decision, args.reviewer, args.note); result = {"status": "review_recorded"}
        elif args.command == "find":
            result = mapper.find_questions(args.concept, args.standard, args.include_candidates)
    except MappingError as exc:
        parser.exit(2, str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
