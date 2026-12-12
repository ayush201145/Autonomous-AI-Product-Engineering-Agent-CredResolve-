# Database Schema

All persistent workflow state lives in SQL tables defined in `backend/app/models/entities.py` and managed through Alembic (`backend/alembic/versions/7f34cb50bcfd_initial_schema.py`). Local development defaults to SQLite (`backend/data/resolveops.db` with `PRAGMA foreign_keys=ON` and WAL mode); `DATABASE_URL` can point to PostgreSQL in Docker or production.

## Core Identity & Governance
- `organizations` (`id`, `name`, `slug`, `created_at`) — Tenant boundary for all operational tables.
- `roles` (`id`, `name`, `description`, `permissions_json`) — Defines `ops_analyst`, `product_manager`, `engineer`, and `admin`.
- `users` (`id`, `org_id`, `role_id`, `email`, `full_name`, `hashed_password`, `is_active`) — PBKDF2-SHA256 salted password hashes.
- `provider_configs` (`id`, `org_id`, `provider`, `model`, `base_url`, `allow_local_fallback`, `temperature`, `max_tokens`) — Non-secret LLM provider settings per org.
- `audit_events` (`id`, `org_id`, `actor_user_id`, `actor_role`, `action`, `entity_type`, `entity_id`, `details_json`, `created_at`) — Indexed immutable action log (`ix_audit_org_created`).

## Conversations & Requirement State
- `conversations` (`id`, `org_id`, `user_id`, `title`, `status`, `workflow_stage`, `active_agent`, `scenario_tag`)
- `messages` (`id`, `conversation_id`, `sender_role`, `author_name`, `content`, `metadata_json`, `created_at`)
- `requirements` (`id`, `conversation_id`, `issue_id`, `structured_slots_json`, `answered_questions_json`, `missing_fields_json`, `assumptions_challenged_json`, `completeness_score`, `ready_for_routing`)

## Issues, Classification & Investigation
- `issues` (`id`, `org_id`, `conversation_id`, `reporter_id`, `assignee_id`, `issue_key`, `title`, `description`, `current_type`, `status`, `priority`, `blockers_json`, `dependencies_json`, `suggested_next_actions_json`, `resolution_summary`, `failure_injection_mode`)
- `classifications` (`id`, `issue_id`, `category`, `confidence`, `rationale`, `evidence_json`, `model_used`, `is_current`) — Preserves every reclassification; `is_current=true` identifies the active classification.
- `investigations` (`id`, `issue_id`, `expected_behavior`, `actual_behavior`, `status`, `hypotheses_json`, `root_cause`, `target_file`, `proposed_patch_diff`, `patched_content`, `test_command`, `test_exit_code`, `test_output`, `pr_reference`, `attempt_count`, `escalated_reason`)
- `evidence` (`id`, `investigation_id`, `issue_id`, `source_type`, `title`, `summary`, `raw_snippet`, `metadata_json`)

## Product Management, Conflicts & Approvals
- `prds` (`id`, `org_id`, `issue_id`, `title`, `current_version`, `status`, `business_problem`, `affected_users_json`, `business_impact`, `existing_capabilities_json`, `proposed_solution`, `alternative_solutions_json`, `requirements_json`, `edge_cases_json`, `acceptance_criteria_json`, `success_metrics_json`, `dependencies_json`, `unanswered_questions_json`)
- `prd_revisions` (`id`, `prd_id`, `version`, `snapshot_json`, `change_summary`, `created_by_id`, `was_approved`) — Unique constraint `(prd_id, version)`.
- `requirement_conflicts` (`id`, `prd_id`, `issue_id`, `stakeholder_a`, `statement_a`, `stakeholder_b`, `statement_b`, `conflict_field`, `explanation`, `status`, `resolution_note`, `resolved_by_id`)
- `tickets` (`id`, `org_id`, `issue_id`, `prd_id`, `ticket_key`, `title`, `description`, `ticket_type`, `status`, `assignee_id`, `dependency_keys_json`, `acceptance_criteria_json`)
- `approvals` (`id`, `org_id`, `issue_id`, `prd_id`, `investigation_id`, `approval_type`, `title`, `description`, `requested_by_agent`, `status`, `decided_by_id`, `decision_note`, `payload_json`)
- `follow_ups` (`id`, `issue_id`, `target_role_or_user`, `channel`, `message`, `status`, `due_at`)

## Knowledge, Feedback & AI Telemetry
- `knowledge_documents` (`id`, `org_id`, `doc_type`, `title`, `content`, `source_ref`, `status`, `tags_json`, `embedding_json`, `feedback_score`)
- `feedback` (`id`, `org_id`, `user_id`, `issue_id`, `knowledge_doc_id`, `classification_id`, `rating`, `correction_text`, `applied_to_learning`)
- `agent_executions` (`id`, `conversation_id`, `issue_id`, `agent_name`, `provider`, `model`, `status`, `input_summary`, `output_summary`, `prompt_tokens`, `completion_tokens`, `estimated_cost_usd`, `latency_ms`, `error_message`)
- `tool_executions` (`id`, `agent_execution_id`, `issue_id`, `tool_name`, `caller_role`, `permission_granted`, `arguments_json`, `result_summary`, `duration_ms`, `error_message`)
