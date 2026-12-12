import axios from 'axios'
import { message } from 'antd'
import type {
  Dataset, Environment, ModuleNode, Project, ProjectStats, Run, RunCase, Suite, TestCase, TrendPoint,
} from './types'

const http = axios.create({ baseURL: '/api', timeout: 30000 })

export const TOKEN_KEY = 'autotest_token'
export const USER_KEY = 'autotest_user'

http.interceptors.request.use((config) => {
  const token = localStorage.getItem(TOKEN_KEY)
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

http.interceptors.response.use(
  (res) => res,
  (error) => {
    const status = error?.response?.status
    const detail = error?.response?.data?.detail
    if (status === 401) {
      localStorage.removeItem(TOKEN_KEY)
      localStorage.removeItem(USER_KEY)
      if (!location.pathname.startsWith('/login')) {
        location.href = '/login'
      }
    } else {
      message.error(typeof detail === 'string' ? detail : (error.message || '请求失败'))
    }
    return Promise.reject(error)
  },
)

export default http

// ---------------------------------------------------------------- 认证
export const authApi = {
  login: (username: string, password: string) =>
    http.post<{ token: string; user: any }>('/auth/login', { username, password }).then((r) => r.data),
  me: () => http.get('/auth/me').then((r) => r.data),
}

// ---------------------------------------------------------------- 项目
export const projectApi = {
  list: () => http.get<Project[]>('/projects').then((r) => r.data),
  create: (data: { name: string; code?: string; description?: string }) =>
    http.post<Project>('/projects', data).then((r) => r.data),
  update: (id: number, data: any) => http.put<Project>(`/projects/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/projects/${id}`).then((r) => r.data),
  modules: (id: number) => http.get<ModuleNode[]>(`/projects/${id}/modules`).then((r) => r.data),
  createModule: (data: { project_id: number; parent_id?: number; name: string }) =>
    http.post('/modules', data).then((r) => r.data),
  removeModule: (id: number) => http.delete(`/modules/${id}`).then((r) => r.data),
  stats: (id: number) => http.get<ProjectStats>(`/projects/${id}/stats`).then((r) => r.data),
  trend: (id: number, days = 14) =>
    http.get<{ points: TrendPoint[] }>(`/projects/${id}/trend`, { params: { days } }).then((r) => r.data.points),
  topFailures: (id: number) =>
    http.get<{ case_id: number; case_name: string; fail_count: number }[]>(`/projects/${id}/top-failures`).then((r) => r.data),
}

// ---------------------------------------------------------------- 环境
export const envApi = {
  list: (projectId: number) => http.get<Environment[]>(`/projects/${projectId}/environments`).then((r) => r.data),
  create: (data: any) => http.post<Environment>('/environments', data).then((r) => r.data),
  update: (id: number, data: any) => http.put<Environment>(`/environments/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/environments/${id}`).then((r) => r.data),
}

// ---------------------------------------------------------------- 用例
export const caseApi = {
  list: (projectId: number, params: Record<string, any> = {}) =>
    http.get<{ total: number; items: TestCase[] }>(`/projects/${projectId}/cases`, { params }).then((r) => r.data),
  get: (id: number) => http.get<TestCase>(`/cases/${id}`).then((r) => r.data),
  create: (data: any) => http.post<TestCase>('/cases', data).then((r) => r.data),
  update: (id: number, data: any) => http.put<TestCase>(`/cases/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/cases/${id}`).then((r) => r.data),
  batchRemove: (ids: number[]) => http.post('/cases/batch-delete', { ids }).then((r) => r.data),
  previewCode: (id: number) => http.get<{ code: string }>(`/cases/${id}/preview-code`).then((r) => r.data.code),
  debug: (id: number) => http.post<{ run_id: number }>(`/cases/${id}/debug`).then((r) => r.data),
}

// ---------------------------------------------------------------- 数据集
export const datasetApi = {
  list: (projectId: number) => http.get<Dataset[]>(`/projects/${projectId}/datasets`).then((r) => r.data),
  create: (data: any) => http.post<Dataset>('/datasets', data).then((r) => r.data),
  update: (id: number, data: any) => http.put<Dataset>(`/datasets/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/datasets/${id}`).then((r) => r.data),
  upload: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return http.post<{ file_path: string; size: number; name: string }>('/datasets/upload', form,
      { headers: { 'Content-Type': 'multipart/form-data' } }).then((r) => r.data)
  },
  preview: (id: number, limit = 20) =>
    http.get<{ columns: string[]; rows: Record<string, any>[] }>(`/datasets/${id}/preview`,
      { params: { limit } }).then((r) => r.data),
}

// ---------------------------------------------------------------- 套件
export const suiteApi = {
  list: (projectId: number) => http.get<Suite[]>(`/projects/${projectId}/suites`).then((r) => r.data),
  get: (id: number) => http.get<Suite>(`/suites/${id}`).then((r) => r.data),
  create: (data: any) => http.post<Suite>('/suites', data).then((r) => r.data),
  update: (id: number, data: any) => http.put<Suite>(`/suites/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/suites/${id}`).then((r) => r.data),
}

// ---------------------------------------------------------------- 定时任务
export const scheduleApi = {
  list: (projectId: number) => http.get<any[]>(`/projects/${projectId}/schedules`).then((r) => r.data),
  create: (data: any) => http.post('/schedules', data).then((r) => r.data),
  update: (id: number, data: any) => http.put(`/schedules/${id}`, data).then((r) => r.data),
  remove: (id: number) => http.delete(`/schedules/${id}`).then((r) => r.data),
  runNow: (id: number) => http.post<{ run_id: number }>(`/schedules/${id}/run`).then((r) => r.data),
  toggle: (id: number) => http.post(`/schedules/${id}/toggle`).then((r) => r.data),
  jobs: () => http.get<any[]>('/scheduler/jobs').then((r) => r.data),
}

// ---------------------------------------------------------------- 执行
export const runApi = {
  list: (projectId: number, page = 1, size = 20) =>
    http.get<{ total: number; items: Run[] }>('/runs', { params: { project_id: projectId, page, size } })
      .then((r) => r.data),
  create: (data: { project_id: number; case_ids?: number[]; suite_id?: number; environment_id?: number; name?: string }) =>
    http.post<{ run_id: number; total: number }>('/runs', data).then((r) => r.data),
  get: (id: number) => http.get<Run>(`/runs/${id}`).then((r) => r.data),
  cases: (id: number) => http.get<RunCase[]>(`/runs/${id}/cases`).then((r) => r.data),
  log: (id: number) => http.get<{ content: string; exists: boolean }>(`/runs/${id}/log`).then((r) => r.data),
  code: (id: number) => http.get<{ code: string; files: string[]; workspace: string }>(`/runs/${id}/code`).then((r) => r.data),
  cancel: (id: number) => http.post(`/runs/${id}/cancel`).then((r) => r.data),
  remove: (id: number) => http.delete(`/runs/${id}`).then((r) => r.data),
  streamUrl: (id: number) => {
    const token = localStorage.getItem(TOKEN_KEY) || ''
    return `/api/runs/${id}/stream?token=${encodeURIComponent(token)}`
  },
}
