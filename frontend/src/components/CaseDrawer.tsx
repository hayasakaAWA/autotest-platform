import { useEffect, useMemo, useState } from 'react'
import {
  Button, Col, Divider, Drawer, Form, Input, InputNumber, Row, Select, Space, Switch, Tag, message,
} from 'antd'
import { DeleteOutlined, PlusOutlined } from '@ant-design/icons'
import { caseApi, datasetApi } from '../api/client'
import type { AssertionRule, Dataset, ModuleNode, TestCase } from '../api/types'

const { TextArea } = Input

const ASSERT_TYPES = [
  { value: 'status_code', label: 'HTTP 状态码' },
  { value: 'jsonpath', label: 'JSON 路径' },
  { value: 'header', label: '响应头' },
  { value: 'text', label: '响应文本' },
  { value: 'response_time', label: '响应耗时(ms)' },
]

const OPS = [
  { value: 'eq', label: '等于' },
  { value: 'ne', label: '不等于' },
  { value: 'gt', label: '大于' },
  { value: 'ge', label: '大于等于' },
  { value: 'lt', label: '小于' },
  { value: 'le', label: '小于等于' },
  { value: 'contains', label: '包含' },
  { value: 'not_contains', label: '不包含' },
  { value: 'startswith', label: '以…开头' },
  { value: 'endswith', label: '以…结尾' },
  { value: 'regex', label: '正则匹配' },
  { value: 'not_empty', label: '非空' },
]

function flatModules(nodes: ModuleNode[], prefix = ''): { value: number; label: string }[] {
  const out: { value: number; label: string }[] = []
  for (const n of nodes || []) {
    out.push({ value: n.id, label: prefix + n.name })
    if (n.children?.length) out.push(...flatModules(n.children, prefix + '　'))
  }
  return out
}

interface Props {
  open: boolean
  projectId: number
  modules: ModuleNode[]
  editing: TestCase | null
  defaultModuleId?: number
  onClose: () => void
  onSaved: () => void
}

export default function CaseDrawer({ open, projectId, modules, editing, defaultModuleId, onClose, onSaved }: Props) {
  const [form] = Form.useForm()
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (open) {
      datasetApi.list(projectId).then(setDatasets).catch(() => undefined)
    }
  }, [open, projectId])

  useEffect(() => {
    if (!open) return
    form.resetFields()
    if (editing) {
      const heads = JSON.stringify(editing.headers || {}, null, 2)
      const query = JSON.stringify(editing.query || {}, null, 2)
      form.setFieldsValue({
        ...editing,
        headers_text: heads === '{}' ? '' : heads,
        query_text: query === '{}' ? '' : query,
        assertions: editing.assertions?.length
          ? editing.assertions
          : [{ type: 'status_code', op: 'eq', value: 200 }],
        extracts: editing.extracts || [],
      })
    } else {
      form.setFieldsValue({
        module_id: defaultModuleId || 0,
        method: 'GET',
        path: '/',
        body_type: 'json',
        priority: 'P2',
        enabled: true,
        dataset_id: 0,
        assertions: [{ type: 'status_code', op: 'eq', value: 200 }],
        extracts: [],
      })
    }
  }, [open, editing, defaultModuleId, form])

  const moduleOptions = useMemo(() => flatModules(modules), [modules])

  const submit = async () => {
    const v = await form.validateFields()
    let headers: Record<string, any> = {}
    let query: Record<string, any> = {}
    try {
      if (v.headers_text?.trim()) headers = JSON.parse(v.headers_text)
    } catch {
      message.error('请求头不是合法 JSON')
      return
    }
    try {
      if (v.query_text?.trim()) query = JSON.parse(v.query_text)
    } catch {
      message.error('Query 参数不是合法 JSON')
      return
    }

    const payload = {
      project_id: projectId,
      module_id: v.module_id || 0,
      name: v.name,
      description: v.description || '',
      method: v.method,
      path: v.path,
      headers,
      query,
      body: v.body || '',
      body_type: v.body_type || 'json',
      assertions: (v.assertions || []).filter((a: any) => a && a.type).map((a: any) => ({
        type: a.type,
        path: a.path || '',
        op: a.op || 'eq',
        value: a.value,
      })) as AssertionRule[],
      extracts: (v.extracts || []).filter((e: any) => e && e.name).map((e: any) => ({
        name: e.name,
        from: e.from || '',
      })),
      dataset_id: v.dataset_id || 0,
      priority: v.priority,
      tags: v.tags || '',
      enabled: v.enabled !== false,
    }

    setSaving(true)
    try {
      if (editing) {
        await caseApi.update(editing.id, payload)
        message.success('用例已更新')
      } else {
        await caseApi.create(payload)
        message.success('用例已创建')
      }
      onSaved()
      onClose()
    } catch {
      /* 拦截器已提示 */
    } finally {
      setSaving(false)
    }
  }

  return (
    <Drawer
      open={open}
      width={820}
      title={editing ? `编辑用例 #${editing.id}` : '新建接口用例'}
      onClose={onClose}
      destroyOnClose
      extra={
        <Space>
          <Button onClick={onClose}>取消</Button>
          <Button type="primary" loading={saving} onClick={submit}>保存</Button>
        </Space>
      }
    >
      <Form form={form} layout="vertical">
        <Row gutter={12}>
          <Col span={14}>
            <Form.Item name="name" label="用例名称" rules={[{ required: true, message: '请输入用例名称' }]}>
              <Input placeholder="例如：登录成功并提取 token" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="module_id" label="所属模块">
              <Select allowClear placeholder="未分类" options={moduleOptions} />
            </Form.Item>
          </Col>
          <Col span={4}>
            <Form.Item name="priority" label="优先级">
              <Select options={['P0', 'P1', 'P2', 'P3'].map((p) => ({ value: p, label: p }))} />
            </Form.Item>
          </Col>
        </Row>

        <Divider orientation="left" plain style={{ margin: '4px 0 14px' }}>请求</Divider>

        <Row gutter={12}>
          <Col span={5}>
            <Form.Item name="method" label="方法">
              <Select options={['GET', 'POST', 'PUT', 'DELETE', 'PATCH'].map((m) => ({ value: m, label: m }))} />
            </Form.Item>
          </Col>
          <Col span={19}>
            <Form.Item
              name="path"
              label="请求路径"
              rules={[{ required: true, message: '请输入路径' }]}
              tooltip="以 / 开头会被拼接上环境变量的 base_url；也可以用 ${env.base_url}/xxx 显式指定"
            >
              <Input placeholder="/api/login" />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={12}>
          <Col span={12}>
            <Form.Item name="headers_text" label="请求头 (JSON)" tooltip="支持 ${var.token} 变量">
              <TextArea rows={3} placeholder='{"Authorization": "Bearer ${var.token}"}' />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="query_text" label="Query 参数 (JSON)">
              <TextArea rows={3} placeholder='{"page": 1}' />
            </Form.Item>
          </Col>
        </Row>

        <Row gutter={12}>
          <Col span={5}>
            <Form.Item name="body_type" label="请求体类型">
              <Select
                options={[
                  { value: 'json', label: 'JSON' },
                  { value: 'form', label: 'Form' },
                  { value: 'raw', label: 'Raw' },
                  { value: 'none', label: '无' },
                ]}
              />
            </Form.Item>
          </Col>
          <Col span={19}>
            <Form.Item name="body" label="请求体" tooltip="支持 ${row.xxx}（数据驱动）与 ${var.xxx} 变量">
              <TextArea rows={4} placeholder={'{"user": "${row.user}", "pwd": "${row.pwd}"}'} />
            </Form.Item>
          </Col>
        </Row>

        <Divider orientation="left" plain style={{ margin: '4px 0 14px' }}>断言</Divider>

        <Form.List name="assertions">
          {(fields, { add, remove }) => (
            <div>
              {fields.map((field) => (
                <Row gutter={8} key={field.key} align="middle" style={{ marginBottom: 8 }}>
                  <Col span={6}>
                    <Form.Item name={[field.name, 'type']} noStyle>
                      <Select options={ASSERT_TYPES} />
                    </Form.Item>
                  </Col>
                  <Col span={6}>
                    <Form.Item name={[field.name, 'path']} noStyle>
                      <Input placeholder="$.data.token" />
                    </Form.Item>
                  </Col>
                  <Col span={4}>
                    <Form.Item name={[field.name, 'op']} noStyle>
                      <Select options={OPS} />
                    </Form.Item>
                  </Col>
                  <Col span={6}>
                    <Form.Item name={[field.name, 'value']} noStyle>
                      <Input placeholder="期望值" />
                    </Form.Item>
                  </Col>
                  <Col span={2}>
                    <Button type="text" danger icon={<DeleteOutlined />} onClick={() => remove(field.name)} />
                  </Col>
                </Row>
              ))}
              <Button type="dashed" block icon={<PlusOutlined />} onClick={() => add({ type: 'jsonpath', op: 'eq' })}>
                添加断言
              </Button>
            </div>
          )}
        </Form.List>

        <Divider orientation="left" plain style={{ margin: '18px 0 14px' }}>
          变量提取 <Tag color="blue" style={{ marginLeft: 8 }}>供后续用例用 ${'{'}var.名称{'}'}</Tag>
        </Divider>

        <Form.List name="extracts">
          {(fields, { add, remove }) => (
            <div>
              {fields.map((field) => (
                <Row gutter={8} key={field.key} align="middle" style={{ marginBottom: 8 }}>
                  <Col span={8}>
                    <Form.Item name={[field.name, 'name']} noStyle>
                      <Input placeholder="变量名，如 token" />
                    </Form.Item>
                  </Col>
                  <Col span={14}>
                    <Form.Item name={[field.name, 'from']} noStyle>
                      <Input placeholder="取值路径，如 $.data.token" />
                    </Form.Item>
                  </Col>
                  <Col span={2}>
                    <Button type="text" danger icon={<DeleteOutlined />} onClick={() => remove(field.name)} />
                  </Col>
                </Row>
              ))}
              <Button type="dashed" block icon={<PlusOutlined />} onClick={() => add({ name: '', from: '' })}>
                添加提取规则
              </Button>
            </div>
          )}
        </Form.List>

        <Divider orientation="left" plain style={{ margin: '18px 0 14px' }}>其他</Divider>

        <Row gutter={12}>
          <Col span={10}>
            <Form.Item name="dataset_id" label="数据驱动数据集" tooltip="选中后，数据集每一行都会跑一次本用例">
              <Select
                allowClear
                placeholder="不使用（单次执行）"
                options={datasets.map((d) => ({ value: d.id, label: `${d.name}（${d.source_type}）` }))}
              />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="tags" label="标签">
              <Input placeholder="冒烟,登录" />
            </Form.Item>
          </Col>
          <Col span={6}>
            <Form.Item name="enabled" label="启用" valuePropName="checked">
              <Switch />
            </Form.Item>
          </Col>
        </Row>

        <Form.Item name="description" label="说明">
          <TextArea rows={2} placeholder="这条用例在验证什么" />
        </Form.Item>
      </Form>
    </Drawer>
  )
}
