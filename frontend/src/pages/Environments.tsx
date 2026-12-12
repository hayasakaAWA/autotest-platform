import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  Alert, Button, Card, Empty, Form, Input, Modal, Popconfirm, Space, Switch, Table, Tag, Typography, message,
} from 'antd'
import { DeleteOutlined, EditOutlined, PlusOutlined } from '@ant-design/icons'
import { envApi } from '../api/client'
import type { Environment } from '../api/types'

const { Text, Title } = Typography
const { TextArea } = Input

export default function Environments() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const [rows, setRows] = useState<Environment[]>([])
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Environment | null>(null)
  const [form] = Form.useForm()

  const load = async () => setRows(await envApi.list(projectId))

  useEffect(() => {
    load().catch(() => undefined)
  }, [projectId])

  const submit = async () => {
    const v = await form.validateFields()
    let headers = {}
    let variables = {}
    try {
      headers = v.headers_text?.trim() ? JSON.parse(v.headers_text) : {}
      variables = v.variables_text?.trim() ? JSON.parse(v.variables_text) : {}
    } catch {
      message.error('JSON 格式不正确')
      return
    }
    const payload = {
      project_id: projectId,
      name: v.name,
      base_url: v.base_url,
      headers,
      variables,
      is_default: !!v.is_default,
    }
    if (editing) {
      await envApi.update(editing.id, payload)
    } else {
      await envApi.create(payload)
    }
    message.success('已保存')
    setOpen(false)
    setEditing(null)
    form.resetFields()
    load()
  }

  const openEdit = (env: Environment | null) => {
    setEditing(env)
    form.resetFields()
    if (env) {
      form.setFieldsValue({
        ...env,
        headers_text: JSON.stringify(env.headers || {}, null, 2),
        variables_text: JSON.stringify(env.variables || {}, null, 2),
      })
    } else {
      form.setFieldsValue({ is_default: false, base_url: 'http://127.0.0.1:8899' })
    }
    setOpen(true)
  }

  return (
    <Card
      size="small"
      title={<Title level={5} style={{ margin: 0 }}>环境配置</Title>}
      extra={<Button type="primary" icon={<PlusOutlined />} onClick={() => openEdit(null)}>新建环境</Button>}
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="环境变量在用例里用 ${env.xxx} 引用"
        description="例如 base_url 会自动拼在只写路径的用例前面；headers 会合并进每条请求；variables 里的键可以用 ${env.键名} 取值。"
      />

      <Table<Environment>
        rowKey="id"
        size="small"
        dataSource={rows}
        pagination={false}
        locale={{ emptyText: <Empty description="还没有环境，先建一个" /> }}
        columns={[
          {
            title: '环境',
            dataIndex: 'name',
            render: (v, r) => (
              <Space>
                <Text strong>{v}</Text>
                {r.is_default && <Tag color="green">默认</Tag>}
              </Space>
            ),
          },
          { title: 'base_url', dataIndex: 'base_url', render: (v) => <Text code>{v || '-'}</Text> },
          {
            title: '全局请求头',
            dataIndex: 'headers',
            render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{JSON.stringify(v)}</Text>,
          },
          {
            title: '变量',
            dataIndex: 'variables',
            render: (v) => <Text type="secondary" style={{ fontSize: 12 }}>{JSON.stringify(v)}</Text>,
          },
          {
            title: '操作',
            width: 160,
            render: (_, r) => (
              <Space size={2}>
                <Button size="small" type="link" icon={<EditOutlined />} onClick={() => openEdit(r)}>编辑</Button>
                <Popconfirm title="删除该环境？" onConfirm={async () => { await envApi.remove(r.id); message.success('已删除'); load() }}>
                  <Button size="small" type="link" danger icon={<DeleteOutlined />} />
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={open}
        title={editing ? '编辑环境' : '新建环境'}
        onCancel={() => setOpen(false)}
        onOk={submit}
        okText="保存"
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="name" label="环境名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="例如：测试环境" />
          </Form.Item>
          <Form.Item name="base_url" label="base_url" rules={[{ required: true, message: '请输入地址' }]}>
            <Input placeholder="http://127.0.0.1:8899" />
          </Form.Item>
          <Form.Item name="headers_text" label="全局请求头 (JSON)">
            <TextArea rows={3} placeholder='{"Content-Type": "application/json"}' />
          </Form.Item>
          <Form.Item name="variables_text" label="环境变量 (JSON)">
            <TextArea rows={3} placeholder='{"timeout": 30}' />
          </Form.Item>
          <Form.Item name="is_default" label="设为默认环境" valuePropName="checked">
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  )
}
