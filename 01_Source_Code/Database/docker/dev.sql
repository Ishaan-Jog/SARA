INSERT INTO public.departments (name, sla_hours) VALUES
    ('Water Supply',48), ('Electricity',72), ('Road',120), ('Sanitation',24);
INSERT INTO public.categories (code,name,department_id,sla_hours) VALUES
    ('low_water_pressure','Low water pressure',1,72),
    ('water_leakage','Water leakage',1,48),
    ('drainage','Blocked drainage',4,36),
    ('garbage','Garbage collection',4,24),
    ('streetlight','Streetlight issue',2,48),
    ('pothole','Pothole / damaged road',3,120);