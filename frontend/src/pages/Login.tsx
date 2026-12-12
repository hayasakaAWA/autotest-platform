import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { Button, Card, Form, Input, Typography, message } from 'antd'
import { ApiOutlined, LockOutlined, UserOutlined } from '@ant-design/icons'
import { authApi } from '../api/client'
import { useAuth } from '../stores/auth'

const { Title, Text } = Typography

export default function Login() {
  const [loading, setLoading] = useState(false)
  const navigate = useNavigate()
  const location = useLocation() as any
  const login = useAuth((s) => s.login)

  const onFinish = async (values: { username: string; password: string }) => {
    setLoading(true)
    try {
      const res = await authApi.login(values.username, values.password)
      login(res.token, res.user)
      message.success(`欢迎回来，${res.user.real_name || res.user.username}`)
      navigate(location.state?.from || '/projects', { replace: true })
    } catch {
      /* 拦截器已提示 */
    } finally {
      setLoading(false)
    }
  }

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(135deg, #0b1f3a 0%, #123a63 55%, #1668dc 130%)',
      }}
    >
      <Card style={{ width: 400, borderRadius: 12, boxShadow: '0 12px 40px rgba(0,0,0,.28)' }}>
        <div style={{ textAlign: 'center', marginBottom: 22 }}>
          <ApiOutlined style={{ fontSize: 34, color: '#1668dc' }} />
          <Title level={4} style={{ margin: '10px 0 4px' }}>
            自动化测试平台
          </Title>
          <Text type="secondary" style={{ fontSize: 12 }}>
            用例管理 · 批量执行 · 报告分析
          </Text>
        </div>

        <Form layout="vertical" onFinish={onFinish} initialValues={{ username: 'admin', password: 'admin123' }}>
          <Form.Item name="username" label="用户名" rules={[{ required: true, message: '请输入用户名' }]}>
            <Input prefix={<UserOutlined />} placeholder="admin" size="large" autoComplete="username" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true, message: '请输入密码' }]}>
            <Input.Password prefix={<LockOutlined />} placeholder="admin123" size="large" autoComplete="current-password" />
          </Form.Item>
          <Button type="primary" htmlType="submit" size="large" block loading={loading}>
            登录
          </Button>
        </Form>

        <div style={{ marginTop: 14, textAlign: 'center' }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            演示账号：admin / admin123
          </Text>
        </div>
      </Card>
    </div>
  )
}
