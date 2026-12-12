import { useEffect, useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate } from 'react-router-dom'
import { Avatar, Dropdown, Layout, Menu, Select, Space, Typography } from 'antd'
import {
  ApiOutlined,
  AppstoreOutlined,
  BarChartOutlined,
  ClockCircleOutlined,
  DatabaseOutlined,
  ExperimentOutlined,
  LogoutOutlined,
  PlayCircleOutlined,
  ProfileOutlined,
  SettingOutlined,
  UserOutlined,
} from '@ant-design/icons'
import { projectApi } from '../api/client'
import type { Project } from '../api/types'
import { useAuth } from '../stores/auth'

const { Header, Sider, Content } = Layout
const { Text } = Typography

export default function MainLayout() {
  const location = useLocation()
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const [projects, setProjects] = useState<Project[]>([])

  const pid = useMemo(() => {
    const m = location.pathname.match(/^\/projects\/(\d+)/)
    return m ? Number(m[1]) : 0
  }, [location.pathname])

  useEffect(() => {
    projectApi.list().then(setProjects).catch(() => undefined)
  }, [])

  const inProject = pid > 0

  const items = [
    { key: '/projects', icon: <AppstoreOutlined />, label: '项目管理' },
    ...(inProject
      ? [
          { key: `/projects/${pid}/cases`, icon: <ProfileOutlined />, label: '用例管理' },
          { key: `/projects/${pid}/suites`, icon: <ExperimentOutlined />, label: '测试套件' },
          { key: `/projects/${pid}/runs`, icon: <PlayCircleOutlined />, label: '执行记录' },
          { key: `/projects/${pid}/schedules`, icon: <ClockCircleOutlined />, label: '定时任务' },
          { key: `/projects/${pid}/reports`, icon: <BarChartOutlined />, label: '测试报告' },
          { key: `/projects/${pid}/datasets`, icon: <DatabaseOutlined />, label: '数据集' },
          { key: `/projects/${pid}/environments`, icon: <SettingOutlined />, label: '环境配置' },
        ]
      : []),
  ]

  const selectedKey = useMemo(() => {
    if (location.pathname.startsWith('/runs/')) return `/projects/${pid}/runs`
    return location.pathname.replace(/\/$/, '') || '/projects'
  }, [location.pathname, pid])

  const currentProject = projects.find((p) => p.id === pid)

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Sider theme="dark" width={208} style={{ position: 'sticky', top: 0, height: '100vh' }}>
        <div style={{ padding: '18px 16px 14px', color: '#fff' }}>
          <Space align="center">
            <ApiOutlined style={{ fontSize: 20, color: '#4dabf7' }} />
            <div>
              <div style={{ fontSize: 14, fontWeight: 600, lineHeight: 1.2 }}>自动化测试平台</div>
              <div style={{ fontSize: 11, color: 'rgba(255,255,255,.45)' }}>pytest + DuckDB</div>
            </div>
          </Space>
        </div>
        <Menu
          theme="dark"
          mode="inline"
          selectedKeys={[selectedKey]}
          items={items}
          onClick={({ key }) => navigate(key)}
          style={{ borderInlineEnd: 'none' }}
        />
      </Sider>

      <Layout>
        <Header
          style={{
            background: '#fff',
            padding: '0 20px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            borderBottom: '1px solid #f0f0f0',
            position: 'sticky',
            top: 0,
            zIndex: 10,
          }}
        >
          <Space size={12}>
            <Select
              style={{ width: 240 }}
              placeholder="切换项目"
              value={pid || undefined}
              onChange={(val) => navigate(`/projects/${val}/cases`)}
              options={projects.map((p) => ({ value: p.id, label: `${p.name}${p.code ? ` (${p.code})` : ''}` }))}
            />
            {currentProject && (
              <Text type="secondary" style={{ fontSize: 12 }}>
                用例 {currentProject.case_count ?? 0} 条
              </Text>
            )}
          </Space>

          <Dropdown
            menu={{
              items: [{ key: 'logout', icon: <LogoutOutlined />, label: '退出登录' }],
              onClick: ({ key }) => {
                if (key === 'logout') {
                  logout()
                  navigate('/login')
                }
              },
            }}
          >
            <Space style={{ cursor: 'pointer' }}>
              <Avatar size="small" icon={<UserOutlined />} style={{ background: '#1668dc' }} />
              <Text>{user?.real_name || user?.username || '未登录'}</Text>
            </Space>
          </Dropdown>
        </Header>

        <Content style={{ padding: 16, overflow: 'auto' }}>
          <Outlet />
        </Content>
      </Layout>
    </Layout>
  )
}
