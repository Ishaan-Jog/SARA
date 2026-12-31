SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
SET default_tablespace = '';
SET default_table_access_method = heap;
CREATE TABLE public.audit_logs (
    id integer NOT NULL,
    complaint_id integer NOT NULL,
    action text NOT NULL,
    actor character varying(100) NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE public.audit_logs ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.audit_logs_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.categories (
    id integer NOT NULL,
    code character varying(50) NOT NULL,
    name character varying(100) NOT NULL,
    department_id integer NOT NULL,
    sla_hours integer NOT NULL,
    CONSTRAINT categories_sla_hours_check CHECK ((sla_hours > 0))
);
ALTER TABLE public.categories ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.categories_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.complaint_embeddings (
    complaint_id integer NOT NULL,
    embedding public.vector(1536) NOT NULL,
    indexed_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    embedding_model text NOT NULL,
    source_hash character(64) NOT NULL
);
CREATE TABLE public.complaints (
    id integer NOT NULL,
    title character varying(100) NOT NULL,
    description text,
    department_id integer NOT NULL,
    locality character varying(100) NOT NULL,
    taluka character varying(100) NOT NULL,
    pincode character varying(6),
    urgency integer DEFAULT 3 NOT NULL,
    status character varying(30) DEFAULT 'Pending'::character varying NOT NULL,
    created_at timestamp with time zone DEFAULT now() NOT NULL,
    ai_metadata jsonb DEFAULT '{}'::jsonb NOT NULL,
    citizen_id integer,
    category_id integer,
    sla_deadline timestamp with time zone,
    resolved_at timestamp with time zone,
    escalated_at timestamp with time zone,
    resolution_note text,
    CONSTRAINT complaints_description_check CHECK ((char_length(TRIM(BOTH FROM description)) <= 1000)),
    CONSTRAINT complaints_locality_check CHECK ((char_length(TRIM(BOTH FROM locality)) >= 2)),
    CONSTRAINT complaints_pincode_check CHECK (((pincode)::text ~ '^[1-9][0-9]{5}$'::text)),
    CONSTRAINT complaints_status_check CHECK (((status)::text = ANY ((ARRAY['Pending'::character varying, 'Assigned'::character varying, 'In Progress'::character varying, 'Resolved'::character varying, 'Rejected'::character varying, 'Reopened'::character varying])::text[]))),
    CONSTRAINT complaints_taluka_check CHECK ((char_length(TRIM(BOTH FROM taluka)) >= 2)),
    CONSTRAINT complaints_title_check CHECK ((char_length(TRIM(BOTH FROM title)) >= 5)),
    CONSTRAINT complaints_urgency_check CHECK (((urgency >= 1) AND (urgency <= 5)))
);
ALTER TABLE public.complaints ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.complaints_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE TABLE public.demo_case_embeddings (
    grievance_id text NOT NULL,
    embedding public.vector(1536) NOT NULL,
    embedding_model text NOT NULL,
    indexed_at timestamp with time zone DEFAULT now() NOT NULL,
    CONSTRAINT demo_case_embeddings_embedding_check CHECK ((public.vector_norm(embedding) > (0)::double precision)),
    CONSTRAINT demo_case_embeddings_embedding_model_check CHECK ((embedding_model = 'text-embedding-3-small'::text))
);
CREATE TABLE public.demo_categories (
    category_id text NOT NULL,
    category text NOT NULL,
    subcategory text NOT NULL,
    responsible_department_id text NOT NULL,
    responsible_department text NOT NULL,
    default_assignee text NOT NULL,
    sla_days integer NOT NULL,
    sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    default_priority text NOT NULL,
    auto_resolution_allowed boolean NOT NULL,
    policy_note text NOT NULL,
    CONSTRAINT demo_categories_default_priority_check CHECK ((default_priority = ANY (ARRAY['LOW'::text, 'MEDIUM'::text, 'HIGH'::text, 'CRITICAL'::text]))),
    CONSTRAINT demo_categories_sla_days_check CHECK ((sla_days > 0))
);
CREATE TABLE public.demo_departments (
    department_id text NOT NULL,
    department_name text NOT NULL,
    service_scope text NOT NULL,
    jurisdiction_type text NOT NULL,
    jurisdiction_mapping text NOT NULL,
    contact_email_demo text NOT NULL,
    contact_channel text NOT NULL,
    mock_webhook_id text NOT NULL,
    is_real_contact boolean NOT NULL,
    notes text NOT NULL
);
CREATE TABLE public.demo_grievances (
    grievance_id text NOT NULL,
    complaint_text text NOT NULL,
    category_id text NOT NULL,
    category text NOT NULL,
    subcategory text NOT NULL,
    department_id text NOT NULL,
    broad_location_taluka text NOT NULL,
    broad_location_locality text NOT NULL,
    submission_date date NOT NULL,
    resolution_date date,
    status text NOT NULL,
    resolution_text text NOT NULL,
    citizen_feedback text NOT NULL,
    priority text NOT NULL,
    sla_days integer NOT NULL,
    sensitive boolean NOT NULL,
    identity_hiding boolean NOT NULL,
    resolution_actor text NOT NULL,
    ai_auto_closed boolean NOT NULL,
    data_origin text NOT NULL,
    CONSTRAINT demo_grievances_check CHECK (((resolution_date IS NULL) OR (resolution_date >= submission_date))),
    CONSTRAINT demo_grievances_data_origin_check CHECK ((data_origin = 'SYNTHETIC_DEMO'::text)),
    CONSTRAINT demo_grievances_priority_check CHECK ((priority = ANY (ARRAY['LOW'::text, 'MEDIUM'::text, 'HIGH'::text, 'CRITICAL'::text]))),
    CONSTRAINT demo_grievances_resolution_actor_check CHECK ((resolution_actor = ANY (ARRAY['HUMAN_OFFICER'::text, 'AI_SYSTEM_DEMO'::text, 'NOT_RESOLVED'::text]))),
    CONSTRAINT demo_grievances_sla_days_check CHECK ((sla_days > 0)),
    CONSTRAINT demo_grievances_status_check CHECK ((status = ANY (ARRAY['Submitted'::text, 'In Progress'::text, 'Resolved'::text, 'Closed'::text])))
);
CREATE VIEW public.demo_rag_eligible AS
 SELECT h.grievance_id,
    h.complaint_text,
    h.category_id,
    h.category,
    h.subcategory,
    h.department_id,
    h.broad_location_taluka,
    h.broad_location_locality,
    h.submission_date,
    h.resolution_date,
    h.status,
    h.resolution_text,
    h.citizen_feedback,
    h.priority,
    h.sla_days,
    h.sensitive,
    h.identity_hiding,
    h.resolution_actor,
    h.ai_auto_closed,
    h.data_origin
   FROM (public.demo_grievances h
     JOIN public.demo_categories c ON ((c.category_id = h.category_id)))
  WHERE ((h.status = ANY (ARRAY['Resolved'::text, 'Closed'::text])) AND (h.resolution_date IS NOT NULL) AND (TRIM(BOTH FROM h.resolution_text) <> ''::text) AND (h.resolution_actor = 'HUMAN_OFFICER'::text) AND (h.ai_auto_closed = false) AND (h.sensitive = false) AND (h.identity_hiding = false) AND (c.sensitive = false) AND (c.identity_hiding = false) AND (h.data_origin = 'SYNTHETIC_DEMO'::text));
CREATE TABLE public.departments (
    id integer NOT NULL,
    name character varying(100) NOT NULL,
    sla_hours integer NOT NULL,
    CONSTRAINT departments_sla_hours_check CHECK ((sla_hours > 0))
);
ALTER TABLE public.departments ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.departments_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
CREATE VIEW public.duplicate_category_policy AS
 SELECT c.id AS category_id,
    m.demo_category_id,
    p.sensitive,
    p.identity_hiding
   FROM ((public.categories c
     JOIN ( VALUES ('pothole'::text,'C001'::text), ('water_leakage'::text,'C003'::text), ('drainage'::text,'C008'::text), ('streetlight'::text,'C009'::text)) m(category_code, demo_category_id) ON (((c.code)::text = m.category_code)))
     JOIN public.demo_categories p ON ((p.category_id = m.demo_category_id)));
CREATE TABLE public.duplicate_proposals (
    id integer NOT NULL,
    incoming_id integer NOT NULL,
    anchor_id integer NOT NULL,
    semantic_similarity double precision NOT NULL,
    hours_apart double precision NOT NULL,
    duplicate_score double precision NOT NULL,
    status text DEFAULT 'pending'::text NOT NULL,
    proposed_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL,
    reviewed_at timestamp with time zone,
    reviewed_by integer,
    review_note text,
    incident_id integer,
    CONSTRAINT duplicate_proposals_check CHECK ((incoming_id <> anchor_id)),
    CONSTRAINT duplicate_proposals_check1 CHECK ((((status = 'pending'::text) AND (reviewed_by IS NULL) AND (reviewed_at IS NULL) AND (review_note IS NULL) AND (incident_id IS NULL)) OR ((status = 'approved'::text) AND (reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (review_note IS NOT NULL) AND (incident_id IS NOT NULL)) OR ((status = 'rejected'::text) AND (reviewed_by IS NOT NULL) AND (reviewed_at IS NOT NULL) AND (review_note IS NOT NULL) AND (incident_id IS NULL)))),
    CONSTRAINT duplicate_proposals_duplicate_score_check CHECK (((duplicate_score >= (0)::double precision) AND (duplicate_score <= (1)::double precision))),
    CONSTRAINT duplicate_proposals_hours_apart_check CHECK ((hours_apart >= (0)::double precision)),
    CONSTRAINT duplicate_proposals_semantic_similarity_check CHECK (((semantic_similarity >= ('-1'::integer)::double precision) AND (semantic_similarity <= (1)::double precision))),
    CONSTRAINT duplicate_proposals_status_check CHECK ((status = ANY (ARRAY['pending'::text, 'approved'::text, 'rejected'::text])))
);
CREATE SEQUENCE public.duplicate_proposals_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.duplicate_proposals_id_seq OWNED BY public.duplicate_proposals.id;
CREATE TABLE public.incident_members (
    complaint_id integer NOT NULL,
    incident_id integer NOT NULL,
    added_by integer NOT NULL,
    added_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE TABLE public.incidents (
    id integer NOT NULL,
    root_complaint_id integer NOT NULL,
    created_by integer NOT NULL,
    created_at timestamp with time zone DEFAULT CURRENT_TIMESTAMP NOT NULL
);
CREATE SEQUENCE public.incidents_id_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.incidents_id_seq OWNED BY public.incidents.id;
CREATE TABLE public.users (
    id integer NOT NULL,
    username character varying(100) NOT NULL,
    password_hash text NOT NULL,
    role character varying(20) DEFAULT 'citizen'::character varying NOT NULL,
    department_id integer,
    is_active boolean DEFAULT true NOT NULL,
    CONSTRAINT users_check CHECK (((((role)::text = 'officer'::text) AND (department_id IS NOT NULL)) OR (((role)::text = ANY ((ARRAY['citizen'::character varying, 'admin'::character varying])::text[])) AND (department_id IS NULL)))),
    CONSTRAINT users_role_check CHECK (((role)::text = ANY ((ARRAY['citizen'::character varying, 'officer'::character varying, 'admin'::character varying])::text[])))
);
ALTER TABLE public.users ALTER COLUMN id ADD GENERATED ALWAYS AS IDENTITY (
    SEQUENCE NAME public.users_id_seq
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1
);
ALTER TABLE ONLY public.duplicate_proposals ALTER COLUMN id SET DEFAULT nextval('public.duplicate_proposals_id_seq'::regclass);
ALTER TABLE ONLY public.incidents ALTER COLUMN id SET DEFAULT nextval('public.incidents_id_seq'::regclass);
ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.categories
    ADD CONSTRAINT categories_code_key UNIQUE (code);
ALTER TABLE ONLY public.categories
    ADD CONSTRAINT categories_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.complaint_embeddings
    ADD CONSTRAINT complaint_embeddings_pkey PRIMARY KEY (complaint_id);
ALTER TABLE ONLY public.complaints
    ADD CONSTRAINT complaints_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.demo_case_embeddings
    ADD CONSTRAINT demo_case_embeddings_pkey PRIMARY KEY (grievance_id);
ALTER TABLE ONLY public.demo_categories
    ADD CONSTRAINT demo_categories_pkey PRIMARY KEY (category_id);
ALTER TABLE ONLY public.demo_departments
    ADD CONSTRAINT demo_departments_pkey PRIMARY KEY (department_id);
ALTER TABLE ONLY public.demo_grievances
    ADD CONSTRAINT demo_grievances_pkey PRIMARY KEY (grievance_id);
ALTER TABLE ONLY public.departments
    ADD CONSTRAINT departments_name_key UNIQUE (name);
ALTER TABLE ONLY public.departments
    ADD CONSTRAINT departments_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_incoming_id_anchor_id_key UNIQUE (incoming_id, anchor_id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.incident_members
    ADD CONSTRAINT incident_members_pkey PRIMARY KEY (complaint_id);
ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_root_complaint_id_key UNIQUE (root_complaint_id);
ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_username_key UNIQUE (username);
CREATE INDEX complaint_embeddings_ivfflat_idx ON public.complaint_embeddings USING ivfflat (embedding public.vector_cosine_ops) WITH (lists='10');
CREATE INDEX demo_grievances_category_idx ON public.demo_grievances USING btree (category_id);
CREATE INDEX duplicate_proposals_status_idx ON public.duplicate_proposals USING btree (status);
CREATE INDEX idx_complaints_category ON public.complaints USING btree (category_id);
CREATE INDEX idx_complaints_citizen ON public.complaints USING btree (citizen_id);
CREATE INDEX idx_complaints_sla ON public.complaints USING btree (sla_deadline) WHERE ((status)::text <> 'Resolved'::text);
CREATE INDEX incident_members_incident_idx ON public.incident_members USING btree (incident_id);
ALTER TABLE ONLY public.audit_logs
    ADD CONSTRAINT audit_logs_complaint_id_fkey FOREIGN KEY (complaint_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.categories
    ADD CONSTRAINT categories_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.departments(id);
ALTER TABLE ONLY public.complaint_embeddings
    ADD CONSTRAINT complaint_embeddings_complaint_id_fkey FOREIGN KEY (complaint_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.complaints
    ADD CONSTRAINT complaints_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.categories(id);
ALTER TABLE ONLY public.complaints
    ADD CONSTRAINT complaints_citizen_id_fkey FOREIGN KEY (citizen_id) REFERENCES public.users(id);
ALTER TABLE ONLY public.complaints
    ADD CONSTRAINT complaints_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.departments(id);
ALTER TABLE ONLY public.demo_case_embeddings
    ADD CONSTRAINT demo_case_embeddings_grievance_id_fkey FOREIGN KEY (grievance_id) REFERENCES public.demo_grievances(grievance_id) ON DELETE CASCADE;
ALTER TABLE ONLY public.demo_categories
    ADD CONSTRAINT demo_categories_responsible_department_id_fkey FOREIGN KEY (responsible_department_id) REFERENCES public.demo_departments(department_id);
ALTER TABLE ONLY public.demo_grievances
    ADD CONSTRAINT demo_grievances_category_id_fkey FOREIGN KEY (category_id) REFERENCES public.demo_categories(category_id);
ALTER TABLE ONLY public.demo_grievances
    ADD CONSTRAINT demo_grievances_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.demo_departments(department_id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_anchor_id_fkey FOREIGN KEY (anchor_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_incoming_id_fkey FOREIGN KEY (incoming_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.duplicate_proposals
    ADD CONSTRAINT duplicate_proposals_reviewed_by_fkey FOREIGN KEY (reviewed_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.incident_members
    ADD CONSTRAINT incident_members_added_by_fkey FOREIGN KEY (added_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.incident_members
    ADD CONSTRAINT incident_members_complaint_id_fkey FOREIGN KEY (complaint_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.incident_members
    ADD CONSTRAINT incident_members_incident_id_fkey FOREIGN KEY (incident_id) REFERENCES public.incidents(id);
ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_created_by_fkey FOREIGN KEY (created_by) REFERENCES public.users(id);
ALTER TABLE ONLY public.incidents
    ADD CONSTRAINT incidents_root_complaint_id_fkey FOREIGN KEY (root_complaint_id) REFERENCES public.complaints(id);
ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_department_id_fkey FOREIGN KEY (department_id) REFERENCES public.departments(id);
