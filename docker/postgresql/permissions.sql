\set ON_ERROR_STOP on
\getenv web_password WEB_DB_PASSWORD
\getenv analyzer_password ANALYZER_DB_PASSWORD
\getenv knowledge_password KNOWLEDGE_DB_PASSWORD
SELECT 'CREATE ROLE medaudit_web LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='medaudit_web') \gexec
SELECT 'CREATE ROLE medaudit_analyzer LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='medaudit_analyzer') \gexec
SELECT 'CREATE ROLE medaudit_knowledge LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='medaudit_knowledge') \gexec
ALTER ROLE medaudit_web PASSWORD :'web_password';
ALTER ROLE medaudit_analyzer PASSWORD :'analyzer_password';
ALTER ROLE medaudit_knowledge PASSWORD :'knowledge_password';
REVOKE ALL ON DATABASE medaudit FROM PUBLIC;
GRANT CONNECT ON DATABASE medaudit TO medaudit_web, medaudit_analyzer, medaudit_knowledge;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO medaudit_web, medaudit_analyzer, medaudit_knowledge;

GRANT SELECT, INSERT, UPDATE ON users, episodes, analysis_runs TO medaudit_web;
GRANT SELECT, INSERT, UPDATE, DELETE ON password_reset_tokens, sessions, cache, cache_locks, jobs, job_batches, failed_jobs TO medaudit_web;
GRANT USAGE, SELECT ON SEQUENCE users_id_seq, episodes_id_seq, analysis_runs_id_seq, jobs_id_seq, failed_jobs_id_seq, knowledge_sync_runs_id_seq, knowledge_publications_id_seq TO medaudit_web;
GRANT SELECT ON clinical_guidelines, clinical_rule_drafts, clinical_rule_sets TO medaudit_web;
GRANT SELECT, INSERT ON knowledge_sync_runs, knowledge_publications TO medaudit_web;
GRANT UPDATE (source_status, source_checked_at, source_checked_by) ON clinical_guidelines TO medaudit_web;

GRANT SELECT ON clinical_rule_sets TO medaudit_analyzer;
GRANT SELECT (source_id, sha256, source_status, official_metadata, catalog_checked_at) ON clinical_guidelines TO medaudit_analyzer;

GRANT SELECT, INSERT ON clinical_guidelines, clinical_rule_drafts, clinical_rule_sets TO medaudit_knowledge;
GRANT USAGE, SELECT ON SEQUENCE clinical_guidelines_id_seq, clinical_rule_drafts_id_seq, clinical_rule_sets_id_seq, knowledge_sync_runs_id_seq TO medaudit_knowledge;
GRANT SELECT, INSERT, UPDATE ON knowledge_sync_runs TO medaudit_knowledge;
GRANT SELECT, UPDATE ON knowledge_publications TO medaudit_knowledge;
GRANT UPDATE (official_metadata, catalog_checked_at, title, icd_codes, age_group, document, approval_year, examples, draft_rules, automatic_rules, compiler_version) ON clinical_guidelines TO medaudit_knowledge;
