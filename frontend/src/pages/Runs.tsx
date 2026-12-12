import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Button, Card, Empty, Popconfirm, Progress, Space, Table, Tag, Tooltip, Typography, message } from 'antd'
import { PlayCircleOutlined, ReloadOutlined } from '@ant-design/icons'
import { runApi } from '../api/client'
import type { Run } from '../api/types'
import { statusTag } from './Cases'

const { Text, Title } = Typography

export default function Runs() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const navigate = useNavigate()
  const [rows, setRows] = useState<Run[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [size, setSize] = useState(10)
  const [loading, setLoading] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const res = await runApi.list(projectId, page, size)
      setRows(res.items)
      setTotal(res.total)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load().catch(() => undefined)
  }, [projectId, page, size])

  return (
    <Card
      size="small"
      title={<Title level={5} style={{ margin: 0 }}>执行记录</Title>}
      extra={<Button icon={<ReloadOutlined />} onClick={() => load()}>刷新</Button>}
    >
      <Table<Run>
        rowKey="id"
        size="small"
        loading={loading}
        dataSource={rows}
        locale={{ emptyText: <Empty description="还没有执行记录，去「用例管理」勾选用例批量执行" /> }}
        pagination={{
          current: page, pageSize: size, total, showSizeChanger: true,
          showTotal: (t) => `共 ${t} 次执行`,
          onChange: (p, s) => { setPage(p); setSize(s) },
        }}
        columns={[
          {
            title: '批次',
            dataIndex: 'id',
            width: 90,
            render: (v, r) => <a onClick={() => navigate(`/runs/${r.id}`)}>#{v}</a>,
          },
          {
            title: '名称',
            dataIndex: 'name',
            render: (v, r) => (
              <Space direction="vertical" size={0}>
                <a onClick={() => navigate(`/runs/${r.id}`)}>{v || `批次 #${r.id}`}</a>
                <Text type="secondary" style={{ fontSize: 12 }}>{r.created_at}</Text>
              </Space>
            ),
          },
          {
            title: '状态',
            dataIndex: 'status',
            width: 100,
            render: (v) => statusTag(v),
          },
          {
            title: '通过率',
            width: 180,
            render: (_, r) => {
              const rate = r.total ? Math.round((r.passed / r.total) * 100) : 0
              return (
                <Tooltip title={`通过 ${r.passed} / 失败 ${r.failed} / 共 ${r.total}`}>
                  <Progress percent={rate} size="small" status={r.failed ? 'exception' : 'success'} />
                </Tooltip>
              )
            },
          },
          {
            title: '用例数',
            dataIndex: 'total',
            width: 90,
            render: (v, r) => (
              <Space size={4}>
                <Tag color="green">{r.passed}</Tag>
                {r.failed > 0 && <Tag color="red">{r.failed}</Tag>}
              </Space>
            ),
          },
          { title: '耗时', dataIndex: 'duration', width: 90, render: (v) => `${v}s` },
          {
            title: '触发',
            dataIndex: 'trigger_type',
            width: 110,
            render: (v) => (
              <Tag>{v === 'manual' ? '手动' : v === 'debug' ? '调试' : v === 'schedule' ? '定时' : v}</Tag>
            ),
          },
          {
            title: '操作',
            width: 160,
            render: (_, r) => (
              <Space size={2}>
                <Button size="small" type="link" icon={<PlayCircleOutlined />} onClick={() => navigate(`/runs/${r.id}`)}>
                  查看
                </Button>
                <Popconfirm title="删除该执行记录？" onConfirm={async () => { await runApi.remove(r.id); message.success('已删除'); load() }}>
                  <Button size="small" type="link" danger>删除</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
    </Card>
  )
}
