-- Apply after 023_practice_recommendation_pool.sql. Existing matches are preserved.
BEGIN;
SET LOCAL lock_timeout = '5s';

-- Ranking targets are not predicted success probabilities or BKT inputs.
CREATE FUNCTION public.review_target_rate(mastery numeric, artifact_level text)
RETURNS numeric LANGUAGE sql IMMUTABLE AS $$
    SELECT 0.60 + (0.50 - coalesce(mastery, 0.50)) * 0.40
        + CASE artifact_level WHEN 'EASY' THEN 0.15 WHEN 'HARD' THEN -0.15 ELSE 0 END
$$;

CREATE FUNCTION public.review_rank_profile(owner_key uuid)
RETURNS TABLE(code text, mastery numeric, artifact_level text)
LANGUAGE plpgsql STABLE AS $$
BEGIN
    -- A bank-only installation has no BKT evidence; use the cold-start target.
    IF to_regclass('public.learner_concept_state') IS NULL THEN RETURN; END IF;
    IF to_regclass('public.learner_observation_events') IS NULL THEN
        RETURN QUERY SELECT s.concept_code::text,s.mastery::numeric,NULL::text
        FROM public.learner_concept_state s WHERE s.owner_id=owner_key;
        RETURN;
    END IF;
    RETURN QUERY
        SELECT s.concept_code::text, s.mastery::numeric, latest.level
        FROM public.learner_concept_state s
        LEFT JOIN (
            SELECT DISTINCT ON (e.concept_code) e.concept_code,
                CASE WHEN e.difficulty_basis='AI_ESTIMATE' THEN e.difficulty_value END AS level
            FROM public.learner_observation_events e
            WHERE e.owner_id=owner_key AND e.activity='ARTIFACT'
            ORDER BY e.concept_code,e.applied_at DESC,e.id DESC
        ) latest ON latest.concept_code=s.concept_code
        WHERE s.owner_id=owner_key;
END $$;

CREATE FUNCTION public.review_concept_candidates(code text)
RETURNS TABLE(qid uuid,rate numeric) LANGUAGE sql STABLE AS $$
    SELECT q.id,v.source_correct_rate FROM public.questions q
    JOIN public.question_versions v ON v.question_id=q.id
    WHERE q.status='ACTIVE' AND v.delivery_ready AND v.version_no=(
        SELECT max(v2.version_no) FROM public.question_versions v2 WHERE v2.question_id=q.id)
    AND EXISTS (SELECT 1 FROM public.question_version_concepts vc
        JOIN public.concepts pc ON pc.id=vc.concept_id
        WHERE vc.question_version_id=v.id AND pc.code=$1)
$$;

CREATE OR REPLACE FUNCTION public.review_match_ids(code text, target_rate numeric, max_count integer)
RETURNS SETOF uuid LANGUAGE sql STABLE AS $$
    SELECT qid FROM public.review_concept_candidates(code)
    ORDER BY abs(rate-target_rate) NULLS LAST,qid LIMIT max_count
$$;

CREATE OR REPLACE FUNCTION public.register_evaluation_matches(owner_key uuid, result_key uuid)
RETURNS void LANGUAGE sql AS $$
    WITH result AS (
        SELECT job_id,item_index,api_payload->'evaluation' AS ev FROM public.evaluation_results
        WHERE owner_id=owner_key AND id=result_key
    ), codes AS (
        SELECT DISTINCT weak->>'conceptId' AS code FROM result,
            LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(ev->'weakConcepts')='array'
                     THEN ev->'weakConcepts' ELSE '[]'::jsonb END
            ) weak
        UNION
        SELECT ev->>'mainConceptId' FROM result
    ), existing AS (
        SELECT question_id,position_no FROM public.evaluation_recommendations
        WHERE owner_id=owner_key AND evaluation_id=result_key
    ), sibling_priority AS (
        SELECT e.item_index,m.question_id,
            row_number() OVER (PARTITION BY e.id ORDER BY m.position_no,m.question_id) AS position
        FROM result JOIN public.evaluation_results e ON e.job_id=result.job_id
          AND e.owner_id=owner_key AND e.item_index IS DISTINCT FROM result.item_index
        JOIN public.evaluation_recommendations m ON m.evaluation_id=e.id AND m.owner_id=e.owner_id
    ), sibling_use AS (
        SELECT question_id,count(DISTINCT item_index) AS uses
        FROM sibling_priority WHERE position<=3 GROUP BY question_id
    ), targets AS (
        SELECT c.code,coalesce(p.mastery,0.5) AS mastery,
            public.review_target_rate(p.mastery,CASE WHEN ev#>>'{difficulty,basis}'='AI_ESTIMATE'
                THEN ev#>>'{difficulty,value}' END) AS target
        FROM codes c CROSS JOIN result LEFT JOIN public.review_rank_profile(owner_key) p ON p.code=c.code
        WHERE c.code IS NOT NULL
    ), ranked AS (
        SELECT t.code,t.mastery,q.qid,row_number() OVER (PARTITION BY t.code ORDER BY
            coalesce(u.uses,0),abs(q.rate-t.target) NULLS LAST,md5(result_key::text||q.qid::text),q.qid) AS rank
        FROM targets t CROSS JOIN LATERAL public.review_concept_candidates(t.code) q
        LEFT JOIN sibling_use u ON u.question_id=q.qid
        WHERE NOT EXISTS (SELECT 1 FROM existing WHERE question_id=q.qid)
    ), adaptive AS (
        SELECT DISTINCT ON (qid) qid,rank,mastery,code FROM ranked WHERE rank<=3
        ORDER BY qid,rank,mastery,code
    ), additional AS (
        -- Preserve the deployed recommendation pool for high perItemLimit and different difficulty bands.
        SELECT DISTINCT ON (m.id) m.id,c.code,probe.priority,m.rank
        FROM codes c CROSS JOIN (VALUES (0.60,1), (0.80,2), (0.25,3)) AS probe(rate,priority)
        CROSS JOIN LATERAL public.review_match_ids(c.code,probe.rate,8) WITH ORDINALITY AS m(id,rank)
        WHERE c.code IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM existing WHERE question_id=m.id)
          AND NOT EXISTS (SELECT 1 FROM adaptive WHERE qid=m.id)
        ORDER BY m.id,m.rank,c.code,probe.priority
    ), picks AS (
        SELECT qid,0 AS group_no,rank,mastery,code,0 AS priority FROM adaptive
        UNION ALL
        SELECT id,1,rank,0.5,code,priority FROM additional
    )
    INSERT INTO public.evaluation_recommendations(owner_id,evaluation_id,question_id,position_no)
    SELECT owner_key,result_key,qid,coalesce((SELECT max(position_no) FROM existing),0)
        + row_number() OVER (ORDER BY group_no,rank,mastery,code,priority,qid)
    FROM picks
    WHERE NOT EXISTS (SELECT 1 FROM existing CROSS JOIN result
        WHERE NOT (coalesce(ev->'recommendedQuestionIds','[]'::jsonb) ? question_id::text))
    ORDER BY group_no,rank,mastery,code,priority,qid
    LIMIT greatest(0,20-(SELECT count(*) FROM existing))
    ON CONFLICT (evaluation_id,question_id) DO NOTHING
$$;
COMMIT;
