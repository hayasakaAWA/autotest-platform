import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Button, Card, Col, Empty, Form, Input, Modal, Popconfirm, Row, Space, Table, Tag, Typography, message,
} from 'antd'
import { DeleteOutlined, EditOutlined, PlusOutlined, RocketOutlined } from '@ant-design/icons'
import { projectApi } from '../api/client'
import type { Project } from '../api/types'

const { Title, Text, Paragraph } = Typography

export default function Projects() {
  const [list, setList] = useState<Project[]>([])
  const [loading, setLoading] = useState(false)
  const [open, setOpen] = useState(false)
  const [editing, setEditing] = useState<Project | null>(null)
  const [form] = Form.useForm()
  const navigate = useNavigate()

  const load = async () => {
    setLoading(true)
    try {
      setList(await projectApi.list())
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const submit = async () => {
    const values = await form.validateFields()
    if (editing) {
      await projectApi.update(editing.id, values)
      message.success('已保存')
    } else {
      await projectApi.create(values)
      message.success('项目已创建')
    }
    setOpen(false)
    setEditing(null)
    form.resetFields()
    load()
  }

  const totalCases = list.reduce((s, p) => s + (p.case_count || 0), 0)

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={16}>
        <Col span={8}>
          <div className="stat-card">
            <div className="stat-label">项目总数</div>
            <div className="stat-value">{list.length}</div>
          </div>
        </Col>
        <Col span={8}>
          <div className="stat-card">
            <div className="stat-label">用例总数</div>
            <div className="stat-value">{totalCases}</div>
          </div>
        </Col>
        <Col span={8}>
          <div className="stat-card">
            <div className="stat-label">平台能力</div>
            <div style={{ marginTop: 6 }}>
              <Tag color="blue">pytest 执行内核</Tag>
              <Tag color="green">DuckDB 零部署</Tag>
              <Tag color="purple">Excel 直连</Tag>
            </div>
          </div>
        </Col>
      </Row>

      <Card
        title={<Title level={5} style={{ margin: 0 }}>项目列表</Title>}
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => { setEditing(null); form.resetFields(); setOpen(true) }}>
            新建项目
          </Button>
        }
      >
        <Table<Project>
          rowKey="id"
          loading={loading}
          dataSource={list}
          pagination={false}
          locale={{ emptyText: <Empty description="还没有项目，点右上角新建一个" /> }}
          columns={[
            {
              title: '项目',
              dataIndex: 'name',
              render: (v, r) => (
                <Space direction="vertical" size={0}>
                  <a onClick={() => navigate(`/projects/${r.id}/cases`)} style={{ fontWeight: 600 }}>{v}</a>
                  {r.code && <Text type="secondary" style={{ fontSize: 12 }}>{r.code}</Text>}
                </Space>
              ),
            },
            {
              title: '描述',
              dataIndex: 'description',
              render: (v) => <Paragraph ellipsis={{ rows: 2 }} style={{ margin: 0, maxWidth: 460 }} type="secondary">{v || '-'}</Paragraph>,
            },
            {
              title: '用例数',
              dataIndex: 'case_count',
              width: 100,
              render: (v) => <Tag color="blue">{v ?? 0}</Tag>,
            },
            {
              title: '创建时间',
              dataIndex: 'created_at',
              width: 180,
              render: (v) => <Text type="secondary">{v || '-'}</Text>,
            },
            {
              title: '操作',
              width: 230,
              render: (_, r) => (
                <Space>
                  <Button size="small" type="link" icon={<RocketOutlined />} onClick={() => navigate(`/projects/${r.id}/cases`)}>
                    进入
                  </Button>
                  <Button size="small" type="link" icon={<EditOutlined />} onClick={() => { setEditing(r); form.setFieldsValue(r); setOpen(true) }}>
                    编辑
                  </Button>
                  <Popconfirm title="删除项目会连带删除其用例，确认？" onConfirm={async () => { await projectApi.remove(r.id); message.success('已删除'); load() }}>
                    <Button size="small" type="link" danger icon={<DeleteOutlined />}>删除</Button>
                  </Popconfirm>
                </Space>
              ),
            },
          ]}
        />
      </Card>

      <Modal
        open={open}
        title={editing ? '编辑项目' : '新建项目'}
        onCancel={() => { setOpen(false); setEditing(null) }}
        onOk={submit}
        okText="保存"
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }}>
          <Form.Item name="name" label="项目名称" rules={[{ required: true, message: '请输入项目名称' }]}>
            <Input placeholder="例如：电商系统" />
          </Form.Item>
          <Form.Item name="code" label="项目标识">
            <Input placeholder="例如：shop（用于导入导出时识别）" />
          </Form.Item>
          <Form.Item name="description" label="描述">
            <Input.TextArea rows={3} placeholder="项目简介" />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}
