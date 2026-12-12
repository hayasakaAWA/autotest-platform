import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Alert, Button, Card, Empty, Form, Input, Modal, Popconfirm, Select, Space, Switch, Table, Tag, Tooltip, Typography, message,
} from 'antd'
import { ClockCircleOutlined, DeleteOutlined, EditOutlined, PlayCircleOutlined, PlusOutlined, ReloadOutlined } from '@ant-design/icons'
import { envApi, scheduleApi, suiteApi } from '../api/client'

const { Text, Title } = Typography

interface ScheduleRow {
  id: number
  project_id: number
  suite_id: number
  environment_id: number
  name: string
  cron: string
  enabled: boolean
  last_run_at: string | null
  last_run_id: number
  next_run_time: string | null
  suite_name?: string
  env_name?: string
}

const CRON_PRESETS = [
  { value: '0 9 * * *', label: '每天 09:00' },
  { value: '0 18 * * *', label: '每天 18:00' },
  { value: '0 */2 * * *', label: '每 2 小时' },
  { value: '0 9 * * 1', label: '每周一 09:00' },
  { value: '*/30 * * * *', label: '每 30 分钟' },
]

export default function Schedules() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const navigate = useNavigate()

  const [rows, setRows] = useState<ScheduleRow[]>([])
  const [suites, setSuites] = useState<any[]>([])
  const [envs, setEnvs] = useState<any[]>([])
  const [jobs, setJobs] = useState<any[]>([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<ScheduleRow | null>(null)
  const [form] = Form.useForm()

  const load = async () => {
    setRows(await scheduleApi.list(projectId))
    setSuites(await suiteApi.list(projectId))
    setEnvs(await envApi.list(projectId))
    scheduleApi.jobs().then(setJobs).catch(() => undefined)
  }

  useEffect(() => {
    load().catch(() => undefined)
  }, [projectId])

  const openEdit = (row: ScheduleRow | null) => {
    setEditing(row)
    form.resetFields()
    const defaultEnv = envs.find((e) => e.is_default) || envs[0]
    if (row) {
      form.setFieldsValue({ ...row })
    } else {
      form.setFieldsValue({
        cron: '0 9 * * *',
        enabled: true,
        suite_id: suites[0]?.id,
        environment_id: defaultEnv?.id,
        name: suites[0] ? `每日 ${suites[0].name}` : '每日回归',
      })
    }
    setOpen(true)
  }

  const submit = async () => {
    const v = await form.validateFields()
    const payload = {
      project_id: projectId,
      suite_id: v.suite_id,
      environment_id: v.environment_id,
      name: v.name,
      cron: v.cron,
      enabled: v.enabled !== false,
    }
    try {
      if (editing) await scheduleApi.update(editing.id, payload)
      else await scheduleApi.create(payload)
      message.success('已保存')
      setOpen(false)
      setEditing(null)
      load()
    } catch {
      /* 拦截器已提示，cron 非法时后端返回 400 */
    }
  }

  const runNow = async (row: ScheduleRow) => {
    const res = await scheduleApi.runNow(row.id)
    message.success(`已触发批次 #${res.run_id}`)
    navigate(`/runs/${res.run_id}`)
  }

  return (
    <Card
      size="small"
      title={<Title level={5} style={{ margin: 0 }}>定时任务</Title>}
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={() => load()}>刷新</Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={() => openEdit(null)}>新建定时任务</Button>
        </Space>
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="到点自动跑套件，结果和执行页看到的一模一样"
        description={
          <span>
            调度器跑在平台进程内（APScheduler），不额外占端口。cron 采用标准 5 段格式：
            <Text code>分 时 日 月 周</Text>，例如 <Text code>0 9 * * *</Text> 表示每天 9 点。
            当前进程内已注册 <Tag color="blue">{jobs.length}</Tag> 个 job。
          </span>
        }
      />

      <Table<ScheduleRow>
        rowKey="id"
        size="small"
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: <Empty description="还没有定时任务" /> }}
        columns={[
          {
            title: '任务名称',
            dataIndex: 'name',
            render: (v, r) => (
              <Space direction="vertical" size={0}>
                <Text strong>{v}</Text>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  套件：{r.suite_name || '-'}　环境：{r.env_name || '-'}
                </Text>
              </Space>
            ),
          },
          {
            title: 'cron',
            dataIndex: 'cron',
            width: 150,
            render: (v) => (
              <Tooltip title="分 时 日 月 周">
                <Text code>{v}</Text>
              </Tooltip>
            ),
          },
          {
            title: '下次执行',
            dataIndex: 'next_run_time',
            width: 180,
            render: (v, r) =>
              r.enabled ? (
                <Text style={{ color: '#1668dc' }}>{v || '计算中…'}</Text>
              ) : (
                <Text type="secondary">已停用</Text>
              ),
          },
          {
            title: '上次执行',
            dataIndex: 'last_run_at',
            width: 220,
            render: (v, r) =>
              v ? (
                <Space direction="vertical" size={0}>
                  <Text style={{ fontSize: 12 }}>{v}</Text>
                  <a style={{ fontSize: 12 }} onClick={() => navigate(`/runs/${r.last_run_id}`)}>
                    批次 #{r.last_run_id}
                  </a>
                </Space>
              ) : (
                <Text type="secondary">从未执行</Text>
              ),
          },
          {
            title: '启用',
            dataIndex: 'enabled',
            width: 90,
            render: (v, r) => (
              <Switch
                size="small"
                checked={v}
                onChange={async () => {
                  await scheduleApi.toggle(r.id)
                  message.success(v ? '已停用' : '已启用')
                  load()
                }}
              />
            ),
          },
          {
            title: '操作',
            width: 200,
            render: (_, r) => (
              <Space size={2}>
                <Button size="small" type="link" icon={<PlayCircleOutlined />} onClick={() => runNow(r)}>立即执行</Button>
                <Button size="small" type="link" icon={<EditOutlined />} onClick={() => openEdit(r)}>编辑</Button>
                <Popconfirm title="删除该定时任务？" onConfirm={async () => { await scheduleApi.remove(r.id); message.success('已删除'); load() }}>
                  <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={open}
        title={editing ? '编辑定时任务' : '新建定时任务'}
        onCancel={() => setOpen(false)}
        onOk={submit}
        okText="保存"
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="name" label="任务名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="例如：每日 9 点冒烟" />
          </Form.Item>
          <Form.Item name="suite_id" label="执行的套件" rules={[{ required: true, message: '请选择套件' }]}>
            <Select
              placeholder="选择一个套件"
              options={suites.map((s) => ({ value: s.id, label: `${s.name}（${s.case_count ?? 0} 条用例）` }))}
            />
          </Form.Item>
          <Form.Item name="environment_id" label="执行环境">
            <Select
              placeholder="默认环境"
              allowClear
              options={envs.map((e) => ({ value: e.id, label: `${e.name} · ${e.base_url}` }))}
            />
          </Form.Item>
          <Form.Item
            name="cron"
            label="cron 表达式"
            rules={[{ required: true, message: '请输入 cron' }]}
            extra="标准 5 段：分 时 日 月 周。支持 * , - / 等写法"
          >
            <Input placeholder="0 9 * * *" addonBefore={<ClockCircleOutlined />} />
          </Form.Item>
          <Space wrap style={{ marginBottom: 12 }}>
            {CRON_PRESETS.map((p) => (
              <Tag
                key={p.value}
                style={{ cursor: 'pointer' }}
                color={form.getFieldValue('cron') === p.value ? 'blue' : undefined}
                onClick={() => form.setFieldValue('cron', p.value)}
              >
                {p.label}
              </Tag>
            ))}
          </Space>
          <Form.Item name="enabled" label="启用" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
