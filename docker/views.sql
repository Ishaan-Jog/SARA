CREATE VIEW public.duplicate_eligible AS
 SELECT c.id,
    c.title,
    c.description,
    c.category_id,
    c.department_id,
    lower(btrim(regexp_replace((c.taluka)::text, '[[:space:]]+'::text, ' '::text, 'g'::text))) AS taluka_key,
    lower(btrim(regexp_replace((c.locality)::text, '[[:space:]]+'::text, ' '::text, 'g'::text))) AS locality_key,
    NULLIF(btrim((c.pincode)::text), ''::text) AS pincode_key,
    c.created_at,
    e.embedding,
    e.source_hash
   FROM ((public.complaints c
     JOIN public.complaint_embeddings e ON ((e.complaint_id = c.id)))
     JOIN public.duplicate_category_policy p ON ((p.category_id = c.category_id)))
  WHERE (((c.status)::text = ANY ((ARRAY['Pending'::character varying, 'Assigned'::character varying, 'In Progress'::character varying])::text[])) AND (p.sensitive = false) AND (p.identity_hiding = false) AND (e.embedding_model = 'text-embedding-3-small'::text) AND (btrim((c.locality)::text) <> ''::text) AND (btrim((c.taluka)::text) <> ''::text) AND (c.created_at IS NOT NULL));
