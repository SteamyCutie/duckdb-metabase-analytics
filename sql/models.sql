CREATE TABLE staging_311 AS
SELECT trim(unique_key) AS request_id, try_cast(created_date AS TIMESTAMP) AS opened_at,
       try_cast(closed_date AS TIMESTAMP) AS closed_at, upper(trim(borough)) AS borough,
       nullif(trim(complaint_type), '') AS complaint_type
FROM raw_input;

DROP VIEW raw_input;

CREATE TABLE fct_requests AS
SELECT *, opened_at::DATE AS request_date,
       CASE WHEN closed_at >= opened_at THEN epoch(closed_at - opened_at) / 3600 END AS resolution_hours
FROM staging_311
WHERE request_id <> '' AND opened_at IS NOT NULL AND complaint_type IS NOT NULL
  AND borough IN ('BRONX','BROOKLYN','MANHATTAN','QUEENS','STATEN ISLAND');

CREATE VIEW daily_complaints AS
SELECT request_date, borough, complaint_type, count(*) AS requests,
       count(resolution_hours) AS closed_with_duration, sum(resolution_hours) AS total_resolution_hours
FROM fct_requests GROUP BY ALL;
