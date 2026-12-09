/** Shapes returned by the FastAPI backend (see src/nl2sql/api.py). */

export type AgentStatus = 'answered' | 'declined' | 'max_steps' | 'refused_by_model' | 'error';
export type AttemptStatus = 'ok' | 'blocked' | 'db_error';

export interface Attempt {
  sql: string;
  status: AttemptStatus;
  error: string | null;
}

export interface AskResponse {
  question: string;
  status: AgentStatus;
  answer: string;
  sql: string | null;
  columns: string[];
  rows: unknown[][];
  row_count: number;
  attempts: Attempt[];
  model: string;
  latency_s: number;
}

export interface Health {
  status: string;
  model: string;
}

export interface SchemaColumn {
  name: string;
  type: string;
  primary_key: boolean;
  references: string | null;
  values: string[] | null;
}

export interface SchemaTable {
  name: string;
  group: string;
  description: string;
  columns: SchemaColumn[];
}
