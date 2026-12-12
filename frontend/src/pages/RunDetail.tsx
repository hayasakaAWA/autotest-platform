import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Button, Card, Col, Descriptions, Empty, Row, Space, Spin, Table, Tabs, Tag, Typography, message,
} from 'antd'
import { ArrowLeftOutlined, CodeOutlined, ReloadOutlined, StopOutlined } from '@ant-design/icons'
import { runApi } from '../api/client'
import type { Run, RunCase, RunEvent } from '../api/types'
import { statusTag } from './Cases'

const { Text, Title } = Typography

interface LogLine {
  cls: string
  text: string
}

function eventToLine(ev: RunEvent): LogLine | null {
  switch (ev.ev) {
    case 'run_start':
      return { cls: 'log-line-sys', text: `══ ${ev.message || '开始执行'} ══` }
    case 'case_start':
      return { cls: 'log-line-sys', text: `▶ 用例 #${ev.case_id} ${ev.name || ''}  (${ev.method || ''} ${ev.path || ''})` }
    case 'log':
      return { cls: `log-line-${ev.level || 'info'}`, text: ev.message || '' }
    case 'assert':
      return { cls: ev.passed ? 'log-line-pass' : 'log-line-fail', text: ev.message || '' }
    case 'case_end':
      return {
        cls: ev.status === 'passed' ? 'log-line-pass' : 'log-line-fail',
        text: `${ev.status === 'passed' ? '✔ 通过' : '✘ ' + (ev.status === 'error' ? '异常' : '失败')}  ${ev.name || ''}  (${ev.duration ?? 0}s)${ev.error ? '  → ' + ev.error : ''}`,
      }
    case 'run_end':
      return {
        cls: ev.status === 'passed' ? 'log-line-pass' : 'log-line-fail',
        text: `══ ${ev.message || '执行结束'}  耗时 ${ev.duration ?? 0}s ══`,
      }
    case 'raw':
      return { cls: 'log-line-gray', text: ev.message || '' }
    default:
      return null
  }
}

export default function RunDetail() {
  const { runId } = useParams()
  const id = Number(runId)
  const navigate = useNavigate()

  const [run, setRun] = useState<Run | null>(null)
  const [rows, setRows] = useState<RunCase[]>([])
  const [loading, setLoading] = useState(true)
  const [logs, setLogs] = useState<LogLine[]>([])
  const [live, setLive] = useState(false)
  const [code, setCode] = useState('')
  const [files, setFiles] = useState<string[]>([])
  const [fullLog, setFullLog] = useState('')
  const [activeTab, setActiveTab] = useState('log')
  const logRef = useRef<HTMLDivElement>(null)
  const esRef = useRef<EventSource | null>(null)

  const loadRun = async () => {
    const data = await runApi.get(id)
    setRun(data)
    return data
  }
  const loadCases = async () => setRows(await runApi.cases(id))

  useEffect(() => {
    setLoading(true)
    Promise.all([loadRun(), loadCases()])
      .catch(() => undefined)
      .finally(() => setLoading(false))
  }, [id])

  // ---- SSE 实时日志 ----
  useEffect(() => {
    if (!run) return
    if (!['running', 'pending'].includes(run.status)) return

    setLive(true)
    const es = new EventSource(runApi.streamUrl(id))
    esRef.current = es

    es.onmessage = (e) => {
      try {
        const ev = JSON.parse(e.data) as RunEvent
        const line = eventToLine(ev)
        if (line) setLogs((prev) => [...prev.slice(-2000), line])
        if (ev.ev === 'run_end') {
          es.close()
          esRef.current = null
          setLive(false)
          loadRun().catch(() => undefined)
          loadCases().catch(() => undefined)
        }
      } catch {
        /* 忽略非 JSON 行 */
      }
    }
    es.onerror = () => {
      // EventSource 自带重连；批次结束后服务端关闭连接，这里主动收尾
      es.close()
      esRef.current = null
      setLive(false)
    }

    return () => {
      es.close()
      esRef.current = null
      setLive(false)
    }
  }, [run?.status, id])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [logs])

  // 历史批次直接拉完整日志
  useEffect(() => {
    if (!run || ['running', 'pending'].includes(run.status)) return
    if (logs.length > 0) return
    runApi.log(id).then((r) => setFullLog(r.content || '')).catch(() => undefined)
  }, [run?.status, id])

  const showCode = async () => {
    try {
      const res = await runApi.code(id)
      setCode(res.code)
      setFiles(res.files)
      setActiveTab('code')
    } catch {
      message.warning('该批次还没有生成代码')
    }
  }

  const stats = useMemo(() => {
    if (!run) return null
    const rate = run.total ? Math.round((run.passed / run.total) * 1000) / 10 : 0
    return { rate }
  }, [run])

  if (loading) return <Spin style={{ display: 'block', marginTop: 80 }} />
  if (!run) return <Empty description="批次不存在" />

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card
        size="small"
        title={
          <Space>
            <Button size="small" type="text" icon={<ArrowLeftOutlined />} onClick={() => navigate(`/projects/${run.project_id}/runs`)} />
            <Title level={5} style={{ margin: 0 }}>执行详情 #{run.id}</Title>
            {statusTag(run.status)}
            {live && <Tag color="processing" icon={<span>●</span>}>实时</Tag>}
          </Space>
        }
        extra={
          <Space>
            <Button icon={<ReloadOutlined />} onClick={() => { loadRun(); loadCases() }}>刷新</Button>
            <Button icon={<CodeOutlined />} onClick={showCode}>生成的代码</Button>
            {['running', 'pending'].includes(run.status) && (
              <Button danger icon={<StopOutlined />} onClick={async () => {
                await runApi.cancel(id)
                message.success('已请求终止')
              }}>终止</Button>
            )}
          </Space>
        }
      >
        <Row gutter={16}>
          <Col span={6}>
            <div className="stat-label">执行结果</div>
            <div className="stat-value" style={{ color: run.failed ? '#cf1322' : '#389e0d' }}>
              {run.passed}/{run.total}
            </div>
            <Text type="secondary" style={{ fontSize: 12 }}>通过率 {stats?.rate ?? 0}%</Text>
          </Col>
          <Col span={6}>
            <div className="stat-label">失败 / 异常</div>
            <div className="stat-value" style={{ color: run.failed ? '#cf1322' : undefined }}>{run.failed}</div>
            <Text type="secondary" style={{ fontSize: 12 }}>失败用例数</Text>
          </Col>
          <Col span={6}>
            <div className="stat-label">总耗时</div>
            <div className="stat-value">{run.duration}s</div>
            <Text type="secondary" style={{ fontSize: 12 }}>含数据驱动展开项</Text>
          </Col>
          <Col span={6}>
            <div className="stat-label">触发方式</div>
            <div className="stat-value" style={{ fontSize: 18 }}>
              {run.trigger_type === 'manual' ? '手动' : run.trigger_type === 'debug' ? '单条调试' : '定时任务'}
            </div>
            <Text type="secondary" style={{ fontSize: 12 }}>{run.created_at}</Text>
          </Col>
        </Row>
        {run.error && <Alert style={{ marginTop: 12 }} type="error" showIcon message={run.error} />}
      </Card>

      <Card size="small">
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          items={[
            {
              key: 'log',
              label: `执行日志${live ? ' · 实时' : ''}`,
              children: (
                <>
                  {!live && logs.length === 0 && fullLog && (
                    <Alert type="info" showIcon style={{ marginBottom: 8 }}
                      message="这是历史批次的完整日志（含 pytest 原始输出）" />
                  )}
                  <div className="log-panel" ref={logRef}>
                    {logs.length > 0
                      ? logs.map((l, i) => <div key={i} className={l.cls}>{l.text}</div>)
                      : <div className="log-line-gray">{fullLog || (live ? '等待日志输出…' : '暂无日志')}</div>}
                  </div>
                </>
              ),
            },
            {
              key: 'result',
              label: `用例结果 (${rows.length})`,
              children: (
                <Table<RunCase>
                  rowKey="id"
                  size="small"
                  dataSource={rows}
                  pagination={false}
                  expandable={{
                    expandedRowRender: (r) => (
                      <Row gutter={12}>
                        <Col span={12}>
                          <Text strong>请求</Text>
                          <div className="code-panel" style={{ maxHeight: 240 }}>
                            {`${r.method} ${r.url}\n\n` + JSON.stringify(r.request, null, 2)}
                          </div>
                        </Col>
                        <Col span={12}>
                          <Text strong>响应</Text>
                          <div className="code-panel" style={{ maxHeight: 240 }}>
                            {JSON.stringify(r.response, null, 2)}
                          </div>
                        </Col>
                        {r.assertions?.length > 0 && (
                          <Col span={24} style={{ marginTop: 8 }}>
                            <Text strong>断言明细</Text>
                            {r.assertions.map((a: any, i: number) => (
                              <div key={i} style={{ fontSize: 12, color: a.passed ? '#389e0d' : '#cf1322' }}>
                                {a.passed ? '✓' : '✗'} {a.label || a.type} {a.op} 期望 {JSON.stringify(a.expected)} 实际 {JSON.stringify(a.actual)}
                              </div>
                            ))}
                          </Col>
                        )}
                        {r.error && (
                          <Col span={24} style={{ marginTop: 8 }}>
                            <Alert type="error" showIcon message={r.error} />
                          </Col>
                        )}
                      </Row>
                    ),
                  }}
                  columns={[
                    { title: '用例', dataIndex: 'case_name', render: (v) => <Text style={{ fontSize: 13 }}>{v}</Text> },
                    { title: '状态', dataIndex: 'status', width: 90, render: (v) => statusTag(v) },
                    {
                      title: '请求',
                      width: 300,
                      render: (_, r) => (
                        <Text code style={{ fontSize: 12 }}>{r.method} {r.url}</Text>
                      ),
                    },
                    { title: '耗时', dataIndex: 'duration', width: 90, render: (v) => `${v}s` },
                    {
                      title: '失败原因',
                      dataIndex: 'error',
                      render: (v) => (v ? <Text type="danger" style={{ fontSize: 12 }} ellipsis={{ tooltip: v }}>{v}</Text> : '-'),
                    },
                  ]}
                />
              ),
            },
            {
              key: 'code',
              label: '生成的 pytest 工程',
              children: files.length ? (
                <Space direction="vertical" style={{ width: '100%' }}>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    文件：{files.join('、')}　——　把这个目录单独拷走，`pytest` 一样能跑，证明平台不是黑盒。
                  </Text>
                  <div className="code-panel">{code}</div>
                </Space>
              ) : (
                <Empty description="点右上角「生成的代码」加载" />
              ),
            },
          ]}
        />
      </Card>

      <Card size="small" title="基本信息">
        <Descriptions column={3} size="small">
          <Descriptions.Item label="批次 ID">{run.id}</Descriptions.Item>
          <Descriptions.Item label="开始时间">{run.started_at || '-'}</Descriptions.Item>
          <Descriptions.Item label="结束时间">{run.finished_at || '-'}</Descriptions.Item>
          <Descriptions.Item label="环境 ID">{run.environment_id || '-'}</Descriptions.Item>
          <Descriptions.Item label="套件 ID">{run.suite_id || '-'}</Descriptions.Item>
          <Descriptions.Item label="用例 ID">{run.case_ids?.join(', ') || '-'}</Descriptions.Item>
        </Descriptions>
      </Card>
    </Space>
  )
}
