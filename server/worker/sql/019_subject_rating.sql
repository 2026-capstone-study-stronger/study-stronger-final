BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.assessment_runs ADD COLUMN rating_mode text NOT NULL DEFAULT 'PRACTICE'
    CHECK (rating_mode IN ('PRACTICE', 'RATED'));

CREATE TABLE public.course_ratings (
    owner_id uuid NOT NULL REFERENCES public.users(id),
    course_id uuid NOT NULL REFERENCES public.learning_units(id),
    rating integer NOT NULL DEFAULT 1000 CHECK (rating BETWEEN 1000 AND 4500),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (owner_id, course_id)
);

CREATE TABLE public.rating_attempts (
    item_id uuid PRIMARY KEY,
    owner_id uuid NOT NULL,
    question_id uuid NOT NULL REFERENCES public.questions(id),
    course_id uuid REFERENCES public.learning_units(id),
    snapshot jsonb CHECK (jsonb_typeof(snapshot) = 'object'),
    exclusion_reason text CHECK (exclusion_reason IN
        ('RATING_NOT_ESTIMATED', 'UNSUPPORTED_FORMAT', 'NO_COURSE', 'ALREADY_ATTEMPTED')),
    rating_before integer CHECK (rating_before BETWEEN 1000 AND 4500),
    rating_after integer CHECK (rating_after BETWEEN 1000 AND 4500),
    correct_weight numeric(16,15) CHECK (correct_weight BETWEEN 1 AND 1.5),
    FOREIGN KEY (owner_id, item_id) REFERENCES public.assessment_items(owner_id, id) ON DELETE CASCADE,
    CHECK (exclusion_reason IS NOT NULL OR (snapshot IS NOT NULL AND course_id IS NOT NULL)),
    CHECK ((rating_before IS NULL) = (rating_after IS NULL)),
    CHECK ((rating_before IS NULL) = (correct_weight IS NULL)),
    CHECK (exclusion_reason IS NULL OR rating_before IS NULL)
);

CREATE UNIQUE INDEX rating_first_attempt ON public.rating_attempts(owner_id, course_id, question_id)
    WHERE exclusion_reason IS NULL;
CREATE INDEX rating_previous_answer ON public.assessment_items(owner_id, question_id)
    WHERE is_correct IS NOT NULL;

ALTER TABLE public.course_ratings OWNER TO study_rpg_owner;
ALTER TABLE public.rating_attempts OWNER TO study_rpg_owner;
REVOKE ALL ON public.course_ratings, public.rating_attempts FROM PUBLIC;
GRANT SELECT, INSERT ON public.course_ratings, public.rating_attempts TO study_rpg_app;
GRANT UPDATE (rating, updated_at) ON public.course_ratings TO study_rpg_app;
GRANT UPDATE (rating_before, rating_after, correct_weight, exclusion_reason) ON public.rating_attempts TO study_rpg_app;
GRANT UPDATE (rating_mode) ON public.assessment_runs TO study_rpg_app;

COMMIT;
