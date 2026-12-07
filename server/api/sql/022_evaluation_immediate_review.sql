-- 0.10: freeze deliverable bank IDs when the worker commits a completed item.
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE FUNCTION public.review_match_ids(code text, target_rate numeric, max_count integer)
RETURNS SETOF uuid LANGUAGE sql STABLE AS $$
    SELECT q.id FROM public.questions q JOIN public.question_versions v ON v.question_id=q.id
    WHERE q.status='ACTIVE' AND v.delivery_ready AND v.version_no=(
        SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id)
    AND EXISTS (SELECT 1 FROM public.question_version_concepts vc
        JOIN public.concepts pc ON pc.id=vc.concept_id
        WHERE vc.question_version_id=v.id AND pc.code=$1)
    ORDER BY abs(v.source_correct_rate-target_rate) NULLS LAST,q.id LIMIT max_count
$$;

CREATE FUNCTION public.register_evaluation_matches(owner_key uuid, result_key uuid)
RETURNS void LANGUAGE sql AS $$
    WITH result AS (
        SELECT api_payload->'evaluation' AS ev FROM public.evaluation_results
        WHERE owner_id=owner_key AND id=result_key
    ), codes AS (
        SELECT DISTINCT weak->>'conceptId' AS code FROM result,
            LATERAL jsonb_array_elements(ev->'weakConcepts') weak
        UNION
        SELECT ev->>'mainConceptId' FROM result
        WHERE coalesce(jsonb_array_length(ev->'weakConcepts'),0)=0
    ), matches AS (
        SELECT DISTINCT ON (m.id) m.id, codes.code, m.rank
        FROM codes CROSS JOIN LATERAL
            public.review_match_ids(codes.code,0.6,3) WITH ORDINALITY AS m(id,rank)
        WHERE codes.code IS NOT NULL ORDER BY m.id,codes.code,m.rank
    ), existing AS (
        SELECT question_id,position_no FROM public.evaluation_recommendations
        WHERE owner_id=owner_key AND evaluation_id=result_key
    )
    INSERT INTO public.evaluation_recommendations(owner_id,evaluation_id,question_id,position_no)
    SELECT owner_key,result_key,id,
        coalesce((SELECT max(position_no) FROM existing),0)+row_number() OVER (ORDER BY code,rank)
    FROM matches WHERE id NOT IN (SELECT question_id FROM existing)
    ORDER BY code,rank LIMIT 20
    ON CONFLICT (evaluation_id,question_id) DO NOTHING
$$;

CREATE FUNCTION public.on_completed_evaluation_match() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM public.register_evaluation_matches(NEW.owner_id,NEW.result_id);
    RETURN NEW;
END $$;

-- Both legacy import and item workers insert the outcome after any explicit
-- recommendedQuestionIds. A result read never inserts or changes a match.
CREATE TRIGGER evaluation_immediate_review
AFTER INSERT ON public.evaluation_job_outcomes
FOR EACH ROW WHEN (NEW.status='COMPLETED' AND NEW.result_id IS NOT NULL)
EXECUTE FUNCTION public.on_completed_evaluation_match();

SELECT public.register_evaluation_matches(owner_id,result_id)
FROM public.evaluation_job_outcomes WHERE status='COMPLETED' AND result_id IS NOT NULL;

CREATE INDEX ix_run_submission_question_review ON public.assessment_runs(owner_id,source_submission_id,started_at)
WHERE source_submission_id IS NOT NULL AND status='COMPLETED';
COMMIT;
