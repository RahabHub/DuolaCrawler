/**
 * 设置页 — 用户信息 + 管理员 token 管理。
 * Author: Rahab
 */

import { useState, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Typography, Input, Button, Space, List, Tag, message, Descriptions, Divider, Popconfirm,
} from "antd";
import { PlusOutlined, CopyOutlined, StopOutlined } from "@ant-design/icons";
import { fetchMe, updateMe, request } from "../api/client";

const { Title, Text } = Typography;

function SettingsPage() {
  const queryClient = useQueryClient();
  const [nickname, setNickname] = useState("");
  const [email, setEmail] = useState("");

  const { data: me } = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const { data: users, refetch: refetchUsers } = useQuery({
    queryKey: ["users"],
    queryFn: () => request<any[]>("/api/v1/users/list"),
    enabled: me?.role === "admin",
  });

  useEffect(() => {
    if (me) { setNickname(me.nickname || ""); setEmail(me.email || ""); }
  }, [me]);

  const handleSaveProfile = async () => {
    await updateMe(nickname, email);
    message.success("资料已更新");
    queryClient.invalidateQueries({ queryKey: ["me"] });
  };

  const handleCreateUser = async () => {
    const data = await request<{ id: number; token: string }>(
      "/api/v1/users/create?role=user", { method: "POST" }
    );
    await navigator.clipboard.writeText(data.token);
    message.success(`Token 已创建并复制到剪贴板: ${data.token.slice(0, 12)}...`);
    refetchUsers();
  };

  const handleDeactivate = async (userId: number) => {
    await request(`/api/v1/users/${userId}/deactivate`, { method: "PUT" });
    message.success("已停用");
    refetchUsers();
  };

  return (
    <div style={{ maxWidth: 700, margin: "0 auto" }}>
      <Title level={3}>设置</Title>

      {/* 个人资料 */}
      <Card title="个人资料" style={{ marginBottom: 16 }}>
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <div>
            <Text type="secondary">昵称</Text>
            <Input value={nickname} onChange={e => setNickname(e.target.value)} placeholder="设置昵称" />
          </div>
          <div>
            <Text type="secondary">邮箱 (接收告警通知)</Text>
            <Input value={email} onChange={e => setEmail(e.target.value)} placeholder="输入邮箱以接收告警" />
          </div>
          <Button type="primary" onClick={handleSaveProfile}>保存</Button>
        </Space>
      </Card>

      {/* 管理员: 用户管理 */}
      {me?.role === "admin" && (
        <Card
          title="用户管理"
          extra={<Button icon={<PlusOutlined />} onClick={handleCreateUser}>生成 Token</Button>}
        >
          <List
            dataSource={users || []}
            renderItem={(u: any) => (
              <List.Item
                actions={[
                  u.is_active && u.id !== me?.id && (
                    <Popconfirm title="确定停用此用户?" onConfirm={() => handleDeactivate(u.id)} key="deact">
                      <Button size="small" danger icon={<StopOutlined />}>停用</Button>
                    </Popconfirm>
                  ),
                ]}
              >
                <List.Item.Meta
                  title={
                    <Space>
                      <Tag color={u.role === "admin" ? "red" : "blue"}>{u.role}</Tag>
                      {u.nickname || "未命名"}
                      {!u.is_active && <Tag color="default">已停用</Tag>}
                    </Space>
                  }
                  description={
                    <div>
                      <Text
                        copyable={{ text: u.token }}
                        style={{ fontSize: 12, fontFamily: "monospace", wordBreak: "break-all" }}
                      >
                        {u.token}
                      </Text>
                      {u.email && <><br /><Text type="secondary">{u.email}</Text></>}
                    </div>
                  }
                />
              </List.Item>
            )}
          />
        </Card>
      )}

      {/* 审计日志 (仅管理员) */}
      {me?.role === "admin" && <AuditLogPanel />}
    </div>
  );
}

export default SettingsPage;

/** 审计日志子组件 */
function AuditLogPanel() {
  const { data: logs } = useQuery({
    queryKey: ["audit-logs"],
    queryFn: () => request<any[]>("/api/v1/users/audit-logs?limit=50"),
    refetchInterval: 60000,
  });

  const actionLabels: Record<string, string> = {
    create_user: "创建用户", deactivate_user: "停用用户",
    update_alert: "处理告警", generate_report: "生成报告",
  };

  return (
    <Card title="操作审计日志" style={{ marginTop: 16 }}>
      <List
        size="small"
        dataSource={logs || []}
        renderItem={(l: any) => (
          <List.Item>
            <List.Item.Meta
              title={
                <Space>
                  <Tag>{actionLabels[l.action] || l.action}</Tag>
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    {new Date(l.created_at).toLocaleString("zh-CN")}
                  </Text>
                </Space>
              }
              description={l.detail}
            />
          </List.Item>
        )}
      />
    </Card>
  );
}
