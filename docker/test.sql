-- Mirror the existing integration database on a fresh development schema.
DROP INDEX public.complaint_embeddings_ivfflat_idx;
ALTER TABLE public.complaint_embeddings
    DROP CONSTRAINT complaint_embeddings_complaint_id_fkey,
    ADD CONSTRAINT fk_embedding_complaint FOREIGN KEY (complaint_id)
        REFERENCES public.complaints(id) ON DELETE CASCADE,
    ADD CONSTRAINT ck_embedding_model CHECK (embedding_model = 'text-embedding-3-small'),
    ADD CONSTRAINT ck_embedding_nonzero CHECK (public.vector_norm(embedding) > 0);
ALTER TABLE public.complaints
    ALTER COLUMN title TYPE varchar(200),
    ALTER COLUMN description SET NOT NULL,
    ALTER COLUMN pincode SET NOT NULL,
    ALTER COLUMN urgency DROP DEFAULT,
    ALTER COLUMN status TYPE varchar(20),
    DROP COLUMN ai_metadata,
    DROP CONSTRAINT complaints_description_check,
    DROP CONSTRAINT complaints_locality_check,
    DROP CONSTRAINT complaints_pincode_check,
    DROP CONSTRAINT complaints_status_check,
    DROP CONSTRAINT complaints_taluka_check,
    DROP CONSTRAINT complaints_title_check;

INSERT INTO public.departments (name, sla_hours) VALUES
    ('Water Supply',48), ('Electrical',48), ('Road Maintenance',120), ('Sanitation',24);
INSERT INTO public.categories (code,name,department_id,sla_hours) VALUES
    ('low_water_pressure','Low water pressure',1,72),
    ('water_leakage','Water leakage',1,48),
    ('streetlight','Broken streetlight',2,48),
    ('pothole','Potholes',3,120),
    ('drainage','Blocked drainage',4,36),
    ('garbage','Garbage collection',4,24);
