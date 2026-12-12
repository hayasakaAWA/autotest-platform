import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Button, Card, Col, Empty, Input, Modal, Popconfirm, Row, Select, Space, Table, Tag, Tooltip, Tree, Typography, message,
} from 'antd'
import {
  CodeOutlined, DeleteOutlined, EditOutlined, FolderAddOutlined, PlayCircleOutlined, ReloadOutlined, SearchOutlined, ThunderboltOutlined,
} from '@ant-design/icons'
import { caseApi, envApi, projectApi, runApi } from '../api/client'
import type { Environment, ModuleNode, TestCase } from '../api/types'
import CaseDrawer from '../components/CaseDrawer'

const { Text, Title } = Typography

const METHOD_COLOR: Record<string, string> = {
  GET: 'green', POST: 'blue', PUT: 'orange', DELETE: 'red', PATCH: 'purple',
}

const STATUS_TAG: Record<string, { color: string; text: string }> = {
  passed: { color: 'success', text: '通过' },
  failed: { color: 'error', text: '失败' },
  error: { color: 'warning', text: '异常' },
  skipped: { color: 'default', text: '跳过' },
  running: { color: 'processing', text: '执行中' },
  pending: { color: 'default', text: '排队中' },
  canceled: { color: 'default', text: '已取消' },
}

export function statusTag(status?: string) {
  const info = STATUS_TAG[status || ''] || { color: 'default', text: status || '-' }
  return <Tag color={info.color}>{info.text}</Tag>
}

interface TreeNode {
  title: React.ReactNode
  key: string
  children?: TreeNode[]
}

function buildTree(nodes: ModuleNode[]): TreeNode[] {
  return (nodes || []).map((n) => ({
    title: (
      <Space size={4}>
        <span>{n.name}</span>
        <Text type="secondary" style={{ fontSize: 11 }}>{n.case_count ?? 0}</Text>
      </Space>
    ),
    key: String(n.id),
    children: n.children?.length ? buildTree(n.children) : undefined,
  }))
}

export default function Cases() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const navigate = useNavigate()

  const [modules, setModules] = useState<ModuleNode[]>([])
  const [envs, setEnvs] = useState<Environment[]>([])
  const [cases, setCases] = useState<TestCase[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(false)
  const [keyword, setKeyword] = useState('')
  const [priority, setPriority] = useState<string>('')
  const [moduleId, setModuleId] = useState<number>(-1)
  const [selected, setSelected] = useState<number[]>([])
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(10)

  const [drawerOpen, setDrawerOpen] = useState(false)
  const [editing, setEditing] = useState<TestCase | null>(null)

  const [codeOpen, setCodeOpen] = useState(false)
  const [code, setCode] = useState('')

  const [envId, setEnvId] = useState<number | undefined>()
  const [running, setRunning] = useState(false)

  const loadModules = async () => setModules(await projectApi.modules(projectId))
  const loadEnvs = async () => {
    const list = await envApi.list(projectId)
    setEnvs(list)
    const def = list.find((e) => e.is_default) || list[0]
    setEnvId(def?.id)
  }
  const loadCases = async () => {
    setLoading(true)
    try {
      const res = await caseApi.list(projectId, {
        module_id: moduleId >= 0 ? moduleId : undefined,
        keyword: keyword || undefined,
        priority: priority || undefined,
        page, size,
      })
      setCases(res.items)
      setTotal(res.total)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadModules().catch(() => undefined)
    loadEnvs().catch(() => undefined)
  }, [projectId])

  useEffect(() => {
    loadCases().catch(() => undefined)
  }, [projectId, moduleId, priority, page, size])

  const treeData = useMemo<TreeNode[]>(
    () => [{ title: <Space size={4}><span>全部用例</span><Text type="secondary" style={{ fontSize: 11 }}>{total}</Text></Space>, key: '-1' }, ...buildTree(modules)],
    [modules, total],
  )

  const doRun = async () => {
    if (!envId) {
      message.warning('请先在「环境配置」里添加一个环境')
      return
    }
    if (!selected.length) {
      message.warning('请先勾选要执行的用例')
      return
    }
    setRunning(true)
    try {
      const res = await runApi.create({ project_id: projectId, case_ids: selected, environment_id: envId, name: `手动执行 ${selected.length} 条` })
      message.success(`已触发执行，共 ${res.total} 个执行项`)
      navigate(`/runs/${res.run_id}`)
    } finally {
      setRunning(false)
    }
  }

  const doDebug = async (id: number) => {
    const res = await caseApi.debug(id)
    navigate(`/runs/${res.run_id}`)
  }

  const showCode = async (id: number) => {
    const text = await caseApi.previewCode(id)
    setCode(text)
    setCodeOpen(true)
  }

  return (
    <Row gutter={16}>
      <Col span={5}>
        <Card
          size="small"
          title={<span style={{ fontSize: 13 }}>模块目录</span>}
          extra={
            <Tooltip title="新建模块">
              <Button size="small" type="text" icon={<FolderAddOutlined />} onClick={() => {
                let name = ''
                Modal.confirm({
                  title: '新建模块',
                  content: <Input placeholder="模块名称" onChange={(e) => { name = e.target.value }} />,
                  onOk: async () => {
                    if (!name.trim()) return
                    const parent = moduleId > 0 ? moduleId : 0
                    await projectApi.createModule({ project_id: projectId, parent_id: parent, name })
                    message.success('模块已创建')
                    loadModules()
                  },
                })
              }} />
            </Tooltip>
          }
          styles={{ body: { padding: 8, minHeight: 420 } }}
        >
          <Tree
            className="case-tree"
            blockNode
            defaultExpandAll
            selectedKeys={[String(moduleId)]}
            treeData={treeData}
            onSelect={(keys) => {
              setModuleId(Number(keys[0] ?? -1))
              setPage(1)
            }}
          />
        </Card>
      </Col>

      <Col span={19}>
        <Card
          size="small"
          title={<Title level={5} style={{ margin: 0 }}>接口用例</Title>}
          extra={
            <Space>
              <Select
                style={{ width: 180 }}
                placeholder="选择环境"
                value={envId}
                onChange={setEnvId}
                options={envs.map((e) => ({ value: e.id, label: `${e.name} · ${e.base_url}` }))}
              />
              <Button
                type="primary"
                icon={<ThunderboltOutlined />}
                loading={running}
                disabled={!selected.length}
                onClick={doRun}
              >
                批量执行 {selected.length ? `(${selected.length})` : ''}
              </Button>
              <Button icon={<ReloadOutlined />} onClick={() => { loadCases(); loadModules() }} />
            </Space>
          }
        >
          <Space style={{ marginBottom: 12 }} wrap>
            <Input
              allowClear
              prefix={<SearchOutlined />}
              placeholder="搜索用例名称"
              style={{ width: 240 }}
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onPressEnter={() => { setPage(1); loadCases() }}
            />
            <Select
              allowClear
              placeholder="优先级"
              style={{ width: 110 }}
              value={priority || undefined}
              onChange={(v) => { setPriority(v || ''); setPage(1) }}
              options={['P0', 'P1', 'P2', 'P3'].map((p) => ({ value: p, label: p }))}
            />
            <Button onClick={() => { setPage(1); loadCases() }}>查询</Button>
            <Button type="dashed" icon={<span>+</span>} onClick={() => { setEditing(null); setDrawerOpen(true) }}>
              新建用例
            </Button>
          </Space>

          <Table<TestCase>
            rowKey="id"
            size="small"
            loading={loading}
            dataSource={cases}
            locale={{ emptyText: <Empty description="没有用例，点「新建用例」开始" /> }}
            rowSelection={{ selectedRowKeys: selected, onChange: (keys) => setSelected(keys as number[]) }}
            pagination={{
              current: page, pageSize: size, total, showSizeChanger: true,
              showTotal: (t) => `共 ${t} 条`,
              onChange: (p, s) => { setPage(p); setSize(s) },
            }}
            columns={[
              {
                title: '用例名称',
                dataIndex: 'name',
                render: (v, r) => (
                  <Space direction="vertical" size={0}>
                    <a onClick={() => { setEditing(r); setDrawerOpen(true) }} style={{ fontWeight: 500 }}>{v}</a>
                    {r.description && <Text type="secondary" style={{ fontSize: 12 }}>{r.description}</Text>}
                  </Space>
                ),
              },
              {
                title: '请求',
                width: 260,
                render: (_, r) => (
                  <Space size={6}>
                    <Tag color={METHOD_COLOR[r.method] || 'default'} className="method-tag">{r.method}</Tag>
                    <Text code style={{ fontSize: 12 }}>{r.path}</Text>
                  </Space>
                ),
              },
              {
                title: '优先级',
                dataIndex: 'priority',
                width: 80,
                render: (v) => <Tag color={v === 'P0' ? 'red' : v === 'P1' ? 'orange' : 'default'}>{v}</Tag>,
              },
              {
                title: '数据驱动',
                dataIndex: 'dataset_id',
                width: 100,
                render: (v) => (v ? <Tag color="purple">数据集</Tag> : <Text type="secondary">-</Text>),
              },
              {
                title: '状态',
                dataIndex: 'enabled',
                width: 80,
                render: (v) => (v ? <Tag color="green">启用</Tag> : <Tag>停用</Tag>),
              },
              {
                title: '操作',
                width: 220,
                render: (_, r) => (
                  <Space size={2}>
                    <Button size="small" type="link" icon={<PlayCircleOutlined />} onClick={() => doDebug(r.id)}>调试</Button>
                    <Button size="small" type="link" icon={<CodeOutlined />} onClick={() => showCode(r.id)}>代码</Button>
                    <Button size="small" type="link" icon={<EditOutlined />} onClick={() => { setEditing(r); setDrawerOpen(true) }}>编辑</Button>
                    <Popconfirm title="确认删除该用例？" onConfirm={async () => { await caseApi.remove(r.id); message.success('已删除'); loadCases(); loadModules() }}>
                      <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                    </Popconfirm>
                  </Space>
                ),
              },
            ]}
          />
        </Card>
      </Col>

      <CaseDrawer
        open={drawerOpen}
        projectId={projectId}
        modules={modules}
        editing={editing}
        defaultModuleId={moduleId > 0 ? moduleId : 0}
        onClose={() => setDrawerOpen(false)}
        onSaved={() => { loadCases(); loadModules() }}
      />

      <Modal
        open={codeOpen}
        title="平台生成的 pytest 代码"
        width={820}
        footer={null}
        onCancel={() => setCodeOpen(false)}
      >
        <div className="code-panel">{code}</div>
      </Modal>
    </Row>
  )
}
