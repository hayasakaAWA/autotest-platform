import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Card, Col, Empty, Row, Space, Statistic, Table, Tag, Typography } from 'antd'
import { CheckCircleOutlined, CloseCircleOutlined, DashboardOutlined, ThunderboltOutlined } from '@ant-design/icons'
import Chart from '../components/Chart'
import { projectApi } from '../api/client'
import type { ProjectStats, TrendPoint } from '../api/types'
import { statusTag } from './Cases'

const { Title, Text } = Typography

export default function Reports() {
  const { pid } = useParams()
  const projectId = Number(pid)
  const navigate = useNavigate()
  const [stats, setStats] = useState<ProjectStats | null>(null)
  const [trend, setTrend] = useState<TrendPoint[]>([])
  const [failures, setFailures] = useState<{ case_id: number; case_name: string; fail_count: number }[]>([])

  useEffect(() => {
    projectApi.stats(projectId).then(setStats).catch(() => undefined)
    projectApi.trend(projectId, 14).then(setTrend).catch(() => undefined)
    projectApi.topFailures(projectId).then(setFailures).catch(() => undefined)
  }, [projectId])

  const trendOption = {
    tooltip: { trigger: 'axis' },
    legend: { data: ['通过率', '执行数'], top: 0 },
    grid: { left: 40, right: 40, top: 40, bottom: 30 },
    xAxis: { type: 'category', data: trend.map((p) => p.date) },
    yAxis: [
      { type: 'value', name: '通过率(%)', max: 100, min: 0 },
      { type: 'value', name: '执行数' },
    ],
    series: [
      {
        name: '通过率',
        type: 'line',
        smooth: true,
        data: trend.map((p) => p.pass_rate),
        itemStyle: { color: '#1668dc' },
        areaStyle: { opacity: 0.12 },
        markLine: { data: [{ yAxis: 90, name: '目标' }], lineStyle: { type: 'dashed', color: '#faad14' } },
      },
      {
        name: '执行数',
        type: 'bar',
        yAxisIndex: 1,
        data: trend.map((p) => p.total),
        itemStyle: { color: '#b7d4ff' },
        barWidth: 14,
      },
    ],
  }

  const distributeOption = {
    tooltip: { trigger: 'item' },
    legend: { bottom: 0 },
    series: [
      {
        name: '用例分布',
        type: 'pie',
        radius: ['40%', '68%'],
        center: ['50%', '45%'],
        label: { formatter: '{b}: {c}' },
        data: [
          { name: '通过', value: stats?.total_passed ?? 0, itemStyle: { color: '#52c41a' } },
          { name: '失败', value: stats?.total_failed ?? 0, itemStyle: { color: '#ff4d4f' } },
        ],
      },
    ],
  }

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Row gutter={16}>
        <Col span={6}>
          <div className="stat-card">
            <Statistic title="用例总数" value={stats?.case_total ?? 0} prefix={<DashboardOutlined />} />
          </div>
        </Col>
        <Col span={6}>
          <div className="stat-card">
            <Statistic title="执行批次" value={stats?.run_total ?? 0} prefix={<ThunderboltOutlined />} />
          </div>
        </Col>
        <Col span={6}>
          <div className="stat-card">
            <Statistic
              title="近 30 次通过率"
              value={stats?.pass_rate ?? 0}
              precision={1}
              suffix="%"
              valueStyle={{ color: (stats?.pass_rate ?? 0) >= 90 ? '#389e0d' : '#cf1322' }}
              prefix={<CheckCircleOutlined />}
            />
          </div>
        </Col>
        <Col span={6}>
          <div className="stat-card">
            <Statistic
              title="累计失败用例执行"
              value={stats?.total_failed ?? 0}
              prefix={<CloseCircleOutlined />}
              valueStyle={{ color: (stats?.total_failed ?? 0) > 0 ? '#cf1322' : undefined }}
            />
          </div>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col span={16}>
          <Card size="small" title={<Title level={5} style={{ margin: 0 }}>近 14 天通过率趋势</Title>}>
            {trend.length ? <Chart option={trendOption} height={300} /> : <Empty description="还没有执行数据" />}
          </Card>
        </Col>
        <Col span={8}>
          <Card size="small" title={<Title level={5} style={{ margin: 0 }}>通过 / 失败占比</Title>}>
            {(stats?.total_passed || stats?.total_failed) ? (
              <Chart option={distributeOption} height={300} />
            ) : (
              <Empty description="还没有执行数据" />
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={16}>
        <Col span={12}>
          <Card size="small" title={<Title level={5} style={{ margin: 0 }}>失败最多的用例</Title>}>
            <Table
              rowKey="case_id"
              size="small"
              pagination={false}
              dataSource={failures}
              locale={{ emptyText: <Empty description="没有失败用例，很健康" /> }}
              columns={[
                { title: '用例', dataIndex: 'case_name' },
                {
                  title: '失败次数',
                  dataIndex: 'fail_count',
                  width: 110,
                  render: (v: number) => <Tag color={v > 3 ? 'red' : 'orange'}>{v}</Tag>,
                },
              ]}
            />
          </Card>
        </Col>
        <Col span={12}>
          <Card size="small" title={<Title level={5} style={{ margin: 0 }}>最近执行</Title>}>
            <Table
              rowKey="id"
              size="small"
              pagination={false}
              dataSource={stats?.recent_runs || []}
              locale={{ emptyText: <Empty description="还没有执行记录" /> }}
              columns={[
                {
                  title: '批次',
                  dataIndex: 'id',
                  width: 80,
                  render: (v: number) => <a onClick={() => navigate(`/runs/${v}`)}>#{v}</a>,
                },
                { title: '状态', dataIndex: 'status', width: 90, render: (v: string) => statusTag(v) },
                {
                  title: '通过/总数',
                  width: 110,
                  render: (_: any, r: any) => (
                    <Text>{r.passed}/{r.total}</Text>
                  ),
                },
                { title: '耗时', dataIndex: 'duration', width: 80, render: (v: number) => `${v}s` },
              ]}
            />
          </Card>
        </Col>
      </Row>
    </Space>
  )
}
