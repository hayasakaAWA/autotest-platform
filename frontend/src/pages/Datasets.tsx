import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import {
  Alert, Button, Card, Empty, Form, Input, Modal, Popconfirm, Select, Space, Table, Tag, Typography, Upload, message,
} from 'antd'
import { DeleteOutlined, EyeOutlined, InboxOutlined, PlusOutlined } from '@ant-design/icons'
import { datasetApi } from '../api/client'
import type { Dataset } from '../api/types'

const { Text, Title } = Typography

export default function Datasets() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const [rows, setRows] = useState<Dataset[]>([])
  const [loading, setLoading] = useState(false)
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm()

  const [previewOpen, setPreviewOpen] = useState(false)
  const [columns, setColumns] = useState<string[]>([])
  const [previewRows, setPreviewRows] = useState<Record<string, any>[]>([])
  const [previewName, setPreviewName] = useState('')

  const load = async () => {
    setLoading(true)
    try {
      setRows(await datasetApi.list(projectId))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load().catch(() => undefined)
  }, [projectId])

  const submit = async () => {
    const v = await form.validateFields()
    await datasetApi.create({
      project_id: projectId,
      name: v.name,
      source_type: v.source_type,
      file_path: v.file_path || '',
      sheet: v.sheet || '',
      remark: v.remark || '',
    })
    message.success('数据集已保存')
    setOpen(false)
    form.resetFields()
    load()
  }

  const doPreview = async (d: Dataset) => {
    try {
      const res = await datasetApi.preview(d.id, 30)
      setColumns(res.columns)
      setPreviewRows(res.rows)
      setPreviewName(d.name)
      setPreviewOpen(true)
    } catch {
      /* 拦截器已提示 */
    }
  }

  return (
    <Card
      size="small"
      title={<Title level={5} style={{ margin: 0 }}>数据集</Title>}
      extra={
        <Button type="primary" icon={<PlusOutlined />} onClick={() => { form.resetFields(); setOpen(true) }}>
          新建数据集
        </Button>
      }
    >
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="Excel 直接当数据源"
        description="平台通过 DuckDB 的 excel 扩展直接查询 .xlsx 文件，不需要导入数据库。改完 Excel 保存，下一次执行立即生效。只支持 .xlsx / .csv，不支持老式 .xls。"
      />

      <Table<Dataset>
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={rows}
        locale={{ emptyText: <Empty description="还没有数据集" /> }}
        columns={[
          { title: '名称', dataIndex: 'name' },
          {
            title: '类型',
            dataIndex: 'source_type',
            width: 100,
            render: (v) => <Tag color={v === 'excel' ? 'green' : 'blue'}>{v}</Tag>,
          },
          {
            title: '文件',
            dataIndex: 'file_path',
            render: (v, r) => (
              <Space direction="vertical" size={0}>
                <Text code style={{ fontSize: 12 }}>{v || '-'}</Text>
                {r.sheet && <Text type="secondary" style={{ fontSize: 12 }}>Sheet: {r.sheet}</Text>}
              </Space>
            ),
          },
          { title: '说明', dataIndex: 'remark', render: (v) => <Text type="secondary">{v || '-'}</Text> },
          {
            title: '操作',
            width: 170,
            render: (_, r) => (
              <Space size={2}>
                <Button size="small" type="link" icon={<EyeOutlined />} onClick={() => doPreview(r)}>预览</Button>
                <Popconfirm title="删除该数据集？" onConfirm={async () => { await datasetApi.remove(r.id); message.success('已删除'); load() }}>
                  <Button size="small" type="link" danger icon={<DeleteOutlined />}>删除</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        open={open}
        title="新建数据集"
        onCancel={() => setOpen(false)}
        onOk={submit}
        okText="保存"
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 16 }} initialValues={{ source_type: 'excel' }}>
          <Form.Item name="name" label="数据集名称" rules={[{ required: true, message: '请输入名称' }]}>
            <Input placeholder="例如：登录账号数据集" />
          </Form.Item>
          <Form.Item name="source_type" label="数据来源">
            <Select
              options={[
                { value: 'excel', label: 'Excel 文件 (.xlsx)' },
                { value: 'csv', label: 'CSV 文件' },
                { value: 'sql', label: '自定义 SQL' },
              ]}
            />
          </Form.Item>
          <Form.Item name="file_path" label="数据文件" tooltip="上传后自动填充">
            <Input readOnly placeholder="先上传文件" />
          </Form.Item>
          <Upload.Dragger
            accept=".xlsx,.csv,.xlsm"
            showUploadList={false}
            customRequest={async ({ file, onSuccess, onError }: any) => {
              try {
                const res = await datasetApi.upload(file as File)
                form.setFieldValue('file_path', res.file_path)
                message.success(`已上传 ${res.name}`)
                onSuccess?.(res)
              } catch (e) {
                onError?.(e)
              }
            }}
          >
            <p className="ant-upload-drag-icon"><InboxOutlined /></p>
            <p className="ant-upload-text">点击或拖拽 .xlsx / .csv 到这里上传</p>
            <p className="ant-upload-hint" style={{ fontSize: 12 }}>文件保存在项目 uploads 目录，DuckDB 直接查询</p>
          </Upload.Dragger>
          <Form.Item name="sheet" label="Sheet 名称" style={{ marginTop: 16 }} tooltip="留空则读取第一个 Sheet">
            <Input placeholder="例如：登录场景" />
          </Form.Item>
          <Form.Item name="remark" label="说明">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={previewOpen}
        title={`预览：${previewName}`}
        width={860}
        footer={null}
        onCancel={() => setPreviewOpen(false)}
      >
        <Table
          rowKey={(_, i) => String(i)}
          size="small"
          dataSource={previewRows}
          pagination={false}
          scroll={{ x: 'max-content' }}
          columns={columns.map((c) => ({ title: c, dataIndex: c, ellipsis: true }))}
        />
      </Modal>
    </Card>
  )
}
