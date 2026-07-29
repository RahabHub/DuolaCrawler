/**
 * 登录页 — 输入 X-Auth-Token 凭证。
 * Author: Rahab
 */

import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Card, Input, Button, Typography, message, Space } from "antd";
import { KeyOutlined, LoginOutlined } from "@ant-design/icons";
import { setToken } from "../api/client";

const { Title, Text } = Typography;

function LoginPage() {
  const [token, setTokenInput] = useState("");
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleLogin = async () => {
    if (!token.trim()) return;
    setLoading(true);
    try {
      const res = await fetch(`http://localhost:8000/api/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Auth-Token": token.trim() },
      });
      const data = await res.json();
      if (data.code === 0) {
        setToken(token.trim());
        message.success(`欢迎回来，${data.data.nickname || "用户"}`);
        navigate("/");
      } else {
        message.error("凭证无效");
      }
    } catch {
      message.error("连接失败，请确认后端服务已启动");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{
      display: "flex", justifyContent: "center", alignItems: "center",
      minHeight: "100vh", background: "#f5f5f5",
    }}>
      <Card style={{ width: 400, boxShadow: "0 2px 12px rgba(0,0,0,0.08)" }}>
        <Space direction="vertical" size="large" style={{ width: "100%", textAlign: "center" }}>
          <div>
            <KeyOutlined style={{ fontSize: 48, color: "#1677ff", marginBottom: 16 }} />
            <Title level={3} style={{ margin: 0 }}>哆啦舆情监测</Title>
            <Text type="secondary">请输入管理员分配的访问凭证</Text>
          </div>
          <Input.Password
            placeholder="粘贴 X-Auth-Token"
            value={token}
            onChange={(e) => setTokenInput(e.target.value)}
            onPressEnter={handleLogin}
            size="large"
            style={{ fontFamily: "monospace" }}
          />
          <Button
            type="primary"
            icon={<LoginOutlined />}
            onClick={handleLogin}
            loading={loading}
            block
            size="large"
          >
            登录
          </Button>
        </Space>
      </Card>
    </div>
  );
}

export default LoginPage;
