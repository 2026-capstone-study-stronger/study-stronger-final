-- Requires 022_evaluation_immediate_review.sql. Keep registered IDs and
-- admit additional difficulty bands for per-student ranking after evaluation.
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION public.register_evaluation_matches(owner_key uuid, result_key uuid)
RETURNS void LANGUAGE sql AS $$
    WITH result AS (
        SELECT api_payload->'evaluation' AS ev FROM public.evaluation_results
        WHERE owner_id=owner_key AND id=result_key
    ), codes AS (
        SELECT DISTINCT weak->>'conceptId' AS code FROM result,
            LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(ev->'weakConcepts')='array'
                     THEN ev->'weakConcepts' ELSE '[]'::jsonb END
            ) weak
        UNION
        SELECT ev->>'mainConceptId' FROM result
    ), matches AS (
        SELECT DISTINCT ON (m.id) m.id, codes.code, probe.priority, m.rank
        FROM codes CROSS JOIN (VALUES (0.60,1), (0.80,2), (0.25,3)) AS probe(rate,priority)
        CROSS JOIN LATERAL public.review_match_ids(codes.code,probe.rate,8) WITH ORDINALITY AS m(id,rank)
        WHERE codes.code IS NOT NULL
        ORDER BY m.id,m.rank,codes.code,probe.priority
    ), existing AS (
        SELECT question_id,position_no FROM public.evaluation_recommendations
        WHERE owner_id=owner_key AND evaluation_id=result_key
    )
    INSERT INTO public.evaluation_recommendations(owner_id,evaluation_id,question_id,position_no)
    SELECT owner_key,result_key,id,
        coalesce((SELECT max(position_no) FROM existing),0)+row_number() OVER (ORDER BY rank,code,priority,id)
    FROM matches WHERE id NOT IN (SELECT question_id FROM existing)
    ORDER BY rank,code,priority,id
    LIMIT greatest(0,20-(SELECT count(*) FROM existing))
    ON CONFLICT (evaluation_id,question_id) DO NOTHING
$$;

WITH jobs AS (
    SELECT DISTINCT ON (owner_id,submission_id) id,owner_id
    FROM public.processing_jobs WHERE job_kind='EVALUATION'
    ORDER BY owner_id,submission_id,created_at DESC,id DESC
), attempts AS (
    SELECT DISTINCT ON (o.owner_id,o.job_id,o.item_index) o.owner_id,o.result_id,o.status
    FROM public.evaluation_job_outcomes o JOIN jobs j ON j.id=o.job_id AND j.owner_id=o.owner_id
    ORDER BY o.owner_id,o.job_id,o.item_index,o.attempt_no DESC,o.id DESC
)
SELECT public.register_evaluation_matches(owner_id,result_id) FROM attempts
WHERE status='COMPLETED' AND result_id IS NOT NULL;

COMMIT;
