export interface User {
  id: number;
  org_id: number;
  email: string;
  full_name: string;
  role: string;
  permissions: string[];
  is_active: boolean;
  created_at: string;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface DashboardSummary {
  counts: {
    open_requests: number;
    bugs: number;
    feature_requests: number;
    pending_approvals: number;
    under_investigation_or_escalated: number;
    resolved_issues: number;
    open_conflicts: number;
    prds: number;
    conversations: number;
  };
  ai_telemetry: {
    total_agent_runs: number;
    prompt_tokens: number;
    completion_tokens: number;
    estimated_cost_usd: number;
    avg_latency_ms: number;
  };
  recent_activity: Array<{
    id: number;
    action: string;
    actor_role: string;
    entity_type: string;
    entity_id: string;
    details: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface ConversationSummary {
  id: number;
  title: string;
  status: string;
  workflow_stage: string;
  active_agent: string;
  scenario_tag: string | null;
  issue_id: number | null;
  issue_key: string | null;
  issue_type: string | null;
  issue_status: string | null;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  conversation: {
    id: number;
    title: string;
    status: string;
    workflow_stage: string;
    active_agent: string;
    scenario_tag: string | null;
    created_at: string;
    updated_at: string;
  };
  messages: Array<{
    id: number;
    sender_role: string;
    author_name: string;
    content: string;
    metadata: Record<string, unknown>;
    created_at: string;
  }>;
  requirement_state: {
    structured_slots: Record<string, string>;
    answered_questions: string[];
    missing_fields: string[];
    assumptions_challenged: string[];
    completeness_score: number;
    ready_for_routing: boolean;
  } | null;
  issue: {
    id: number;
    issue_key: string;
    title: string;
    current_type: string;
    status: string;
    priority: string;
    blockers: string[];
    suggested_next_actions: string[];
  } | null;
  classifications: Array<{
    id: number;
    category: string;
    confidence: number;
    rationale: string;
    evidence: string[];
    model_used: string;
    is_current: boolean;
    created_at: string;
  }>;
  evidence: Array<{
    id: number;
    source_type: string;
    title: string;
    summary: string;
    raw_snippet: string;
  }>;
  investigation_id: number | null;
  investigation_status: string | null;
  prd_id: number | null;
  prd_status: string | null;
  agent_executions: Array<{
    id: number;
    agent_name: string;
    provider: string;
    model: string;
    status: string;
    output_summary: string;
    latency_ms: number;
    estimated_cost_usd: number;
  }>;
  tool_executions: Array<{
    id: number;
    tool_name: string;
    caller_role: string;
    permission_granted: boolean;
    result_summary: string;
    duration_ms: number;
  }>;
}

export interface IssueListItem {
  id: number;
  issue_key: string;
  conversation_id: number | null;
  title: string;
  current_type: string;
  status: string;
  priority: string;
  blockers: string[];
  dependencies: string[];
  assignee_name: string | null;
  pending_approvals: number;
  investigation_status: string | null;
  test_exit_code: number | null;
  created_at: string;
  updated_at: string;
}

export interface IssueDetail {
  issue: {
    id: number;
    issue_key: string;
    conversation_id: number | null;
    title: string;
    description: string;
    current_type: string;
    status: string;
    priority: string;
    blockers: string[];
    dependencies: string[];
    suggested_next_actions: string[];
    resolution_summary: string | null;
    failure_injection_mode: string | null;
    created_at: string;
    updated_at: string;
  };
  classifications: ConversationDetail["classifications"];
  investigations: Array<{
    id: number;
    expected_behavior: string | null;
    actual_behavior: string | null;
    status: string;
    hypotheses: Array<{ rank: number; hypothesis: string; status: string; target_file?: string }>;
    root_cause: string | null;
    target_file: string | null;
    proposed_patch_diff: string | null;
    test_command: string | null;
    test_exit_code: number | null;
    test_output: string | null;
    pr_reference: string | null;
    attempt_count: number;
    escalated_reason: string | null;
    created_at: string;
  }>;
  evidence: Array<{
    id: number;
    source_type: string;
    title: string;
    summary: string;
    raw_snippet: string;
    created_at: string;
  }>;
  prds: Array<{ id: number; title: string; status: string; version: number }>;
  tickets: Array<{
    id: number;
    ticket_key: string;
    title: string;
    description: string;
    status: string;
    dependencies: string[];
    acceptance_criteria: string[];
  }>;
  approvals: ApprovalItem[];
  followups: Array<{
    id: number;
    target_role_or_user: string;
    message: string;
    status: string;
    created_at: string;
  }>;
  tool_executions: Array<{
    id: number;
    tool_name: string;
    caller_role: string;
    permission_granted: boolean;
    result_summary: string;
    duration_ms: number;
    error_message: string | null;
  }>;
  audit_events: Array<{
    id: number;
    action: string;
    actor_role: string;
    details: Record<string, unknown>;
    created_at: string;
  }>;
}

export interface PRDListItem {
  id: number;
  issue_id: number;
  issue_key: string | null;
  title: string;
  current_version: number;
  status: string;
  open_conflicts: number;
  updated_at: string;
}

export interface PRDDetail {
  prd: {
    id: number;
    issue_id: number;
    issue_key: string | null;
    title: string;
    current_version: number;
    status: string;
    business_problem: string;
    affected_users: string[];
    business_impact: string;
    existing_capabilities: string[];
    proposed_solution: string;
    alternative_solutions: string[];
    requirements: string[];
    edge_cases: string[];
    acceptance_criteria: string[];
    success_metrics: string[];
    dependencies: string[];
    unanswered_questions: string[];
    created_at: string;
    updated_at: string;
  };
  revisions: Array<{
    id: number;
    version: number;
    change_summary: string;
    was_approved: boolean;
    snapshot: Record<string, unknown>;
    created_at: string;
  }>;
  conflicts: Array<{
    id: number;
    stakeholder_a: string;
    statement_a: string;
    stakeholder_b: string;
    statement_b: string;
    conflict_field: string;
    explanation: string;
    status: string;
    resolution_note: string | null;
    created_at: string;
  }>;
  tickets: Array<{
    id: number;
    ticket_key: string;
    title: string;
    status: string;
    acceptance_criteria: string[];
  }>;
}

export interface ApprovalItem {
  id: number;
  issue_id: number | null;
  issue_key?: string | null;
  prd_id: number | null;
  investigation_id: number | null;
  approval_type: string;
  required_permission?: string;
  title: string;
  description: string;
  requested_by_agent?: string;
  status: string;
  decision_note: string | null;
  payload: Record<string, unknown>;
  created_at: string;
  decided_at?: string | null;
}

export interface KnowledgeDoc {
  id: number;
  doc_type: string;
  title: string;
  content: string;
  source_ref: string;
  status: string;
  tags: string[];
  feedback_score: number;
  relevance_score?: number;
  warning?: string | null;
}

export interface ScenarioItem {
  id: string;
  title: string;
  description: string;
  turns: Array<{ content: string; stakeholder_name?: string }>;
}

export interface EvaluationResult {
  has_run?: boolean;
  metrics: Record<string, number | boolean> | null;
  cases: Array<{
    case_id: string;
    title: string;
    expected_category: string;
    actual_category: string;
    expected_status: string;
    actual_status: string;
    passed: boolean;
    grounded: boolean;
  }>;
}
