// 与后端 Pydantic 模型 / 序列化器一一对应的类型
export interface UserInfo {
  id: number
  username: string
  real_name: string
  role: string
}

export interface Project {
  id: number
  name: string
  code: string
  description: string
  owner_id: number
  created_at: string
  case_count?: number
  module_count?: number
}

export interface ModuleNode {
  id: number
  project_id: number
  parent_id: number
  name: string
  sort: number
  case_count?: number
  children?: ModuleNode[]
}

export interface Environment {
  id: number
  project_id: number
  name: string
  base_url: string
  headers: Record<string, any>
  variables: Record<string, any>
  is_default: boolean
}

export interface Dataset {
  id: number
  project_id: number
  name: string
  source_type: 'excel' | 'csv' | 'table' | 'sql'
  file_path: string
  sheet: string
  sql_text: string
  remark: string
  created_at?: string
}

export interface AssertionRule {
  type: string
  path?: string
  op: string
  value?: any
}

export interface ExtractRule {
  name: string
  from: string
}

export interface TestCase {
  id: number
  project_id: number
  module_id: number
  name: string
  description: string
  method: string
  path: string
  headers: Record<string, any>
  query: Record<string, any>
  body: string
  body_type: string
  assertions: AssertionRule[]
  extracts: ExtractRule[]
  dataset_id: number
  priority: string
  tags: string
  enabled: boolean
  created_at?: string
  updated_at?: string
}

export interface Suite {
  id: number
  project_id: number
  name: string
  description: string
  case_ids?: number[]
  case_count?: number
  cases?: { id: number; name: string; method: string; path: string }[]
}

export interface Run {
  id: number
  project_id: number
  suite_id: number
  environment_id: number
  name: string
  trigger_type: string
  status: string
  total: number
  passed: number
  failed: number
  skipped: number
  duration: number
  case_ids: number[]
  error: string
  started_at: string | null
  finished_at: string | null
  created_at: string | null
}

export interface RunCase {
  id: number
  run_id: number
  case_id: number
  case_name: string
  status: string
  method: string
  url: string
  request: Record<string, any>
  response: Record<string, any>
  assertions: any[]
  error: string
  duration: number
}

export interface RunEvent {
  ev: string
  case_id?: number
  uid?: string
  name?: string
  status?: string
  message?: string
  level?: string
  passed?: boolean
  duration?: number
  request?: any
  response?: any
  assertions?: any[]
  error?: string
  total?: number
  passed_count?: number
  failed_count?: number
  [key: string]: any
}

export interface ProjectStats {
  case_total: number
  run_total: number
  pass_rate: number
  total_cases_executed: number
  total_passed: number
  total_failed: number
  today_runs: number
  last_run: Run | null
  recent_runs: Run[]
}

export interface TrendPoint {
  date: string
  runs: number
  total: number
  passed: number
  failed: number
  pass_rate: number
}
