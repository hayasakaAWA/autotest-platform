import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Button, Card, Empty, Form, Input, Modal, Popconfirm, Select, Space, Table, Tag, Typography, message,
} from 'antd'
import { DeleteOutlined, EditOutlined, PlayCircleOutlined, PlusOutlined } from '@ant-design/icons'
import { caseApi, envApi, runApi, suiteApi } from '../api/client'
import type { Environment, Suite, TestCase } from '../api/types'

const { Text, Title } = Typography

export default function Suites() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const navigate = useNavigate()

  const [rows, setRows] = useState<Suite[]>([])
  const [allCases, setAllCases] = useState<TestCase[]>([])
  const [envs, setEnvs] = useState<Environment[]>([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Suite | null>(null)
  const [form] = Form.useForm()

  const load = async () => {
    setRows(await suiteApi.list(projectId))
    const res = await caseApi.list(projectId, { size: 200 })
    setAllCases(res.items)
    setEnvs(await envApi.list(projectId))
  }

  useEffect(() => {
    load().catch(() => undefined)
  }, [projectId])

  const openEdit = (suite: Suite | null) => {
    setEditing(suite)
    form.resetFields()
    if (suite) {
      form.setFieldsValue({
        name: suite.name,
        description: suite.description,
        case_ids: suite.case_ids || [],
      })
    }
    setOpen(true)
  }

  const submit = async () => {
    const v = await form.validateFields()
    const payload = {
      project_id: projectId,
      name: v.name,
      description: v.description || '',
      case_ids: v.case_ids || [],
    }
    if (editing) {
      await suiteApi.update(editing.id, payload)
    } else {
      await suiteApi.create(payload)
    }
    message.success('已保存')
    setOpen(false)
    setEditing(null)
    load()
  }

  const runSuite = async (suite: Suite) => {
    const env = envs.find((e) => e.is_default) || envs[0]
    if (!env) {
      message.warning('请先在「环境配置」里添加环境')
      return
    }
    const res = await runApi.create({
      project_id: projectId, suite_id: suite.id, environment_id: env.id, name: `套件：${suite.name}`,
    })
    message.success(`已触发执行，共 ${res.total} 个执行项`)
    navigate(`/runs/${res.run_id}`)
  }

  return (
    <Card
      size="small"
      title={<Title level={5} style={{ margin: 0 }}>测试套件</Title>}
      extra={<Button type="primary" icon={<PlusOutlined />} onClick={() => openEdit(null)}>新建套件</Button>}
    >
      <Table<Suite>
        rowKey="id"
        size="small"
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: <Empty description="还没有套件，把常用用例组合成一个套件方便批量回归" /> }}
        columns={[
          { title: '套件名称', dataIndex: 'name', render: (v) => <Text strong>{v}</Text> },
          { title: '描述', dataIndex: 'description', render: (v) => <Text type="secondary">{v || '-'}</Text> },
          {
            title: '用例数',
            dataIndex: 'case_count',
            width: 100,
            render: (v) => <Tag color="blue">{v ?? 0}</Tag>,
          },
          {
            title: '操作',
            width: 260,
            render: (_, r) => (
              <Space size={2}>
                <Button size="small" type="link" icon={<PlayCircleOutlined />} onClick={() => runSuite(r)}>执行</Button>
                <Button size="small" type="link" icon={<EditOutlined />} onClick={() => openEdit(r)}>编辑</Button>
                <Popconfirm title="删除该套件？" onConfirm={async () => { await suiteApi.remove(r.id); message.success('已删除'); load() }}>
                  <Button size="small" type="link" danger icon={<DeleteOutlined />}>删除</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={open}
        title={editing ? '编辑套件' : '新建套件'}
        onCancel={() => setOpen(false)}
        onOk={submit}
        okText="保存"
        width={720}
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="name" label="套件名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="例如：冒烟测试" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={2} placeholder="这套用例覆盖什么场景" />
          </Form.Item>
          <Form.Item name="case_ids" label="包含的用例" tooltip="按选择顺序执行，跨用例变量会依次传递">
            <Select
              mode="multiple"
              allowClear
              optionFilterProp="label"
              placeholder="搜索并选择用例"
              style={{ width: '100%' }}
              options={allCases.map((c) => ({
                value: c.id,
                label: `[${c.priority}] ${c.name} (${c.method} ${c.path})`,
              }))}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
