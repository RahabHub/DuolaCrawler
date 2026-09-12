/**
 * 设置页 — 用户资料、邮件订阅与管理员 token 管理。
 * Author: Rahab
 */

import { useState, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Typography, Input, Button, Space, List, Tag, message, Popconfirm,
  Switch, Modal,
} from "antd";
import { PlusOutlined, StopOutlined } from "@ant-design/icons";
import { fetchMe, updateMe, request } from "../api/client";

const { Title, Text } = Typography;

interface ManagedUser {
  id: number;
  nickname: string | null;
  email: string | null;
  role: string;
  is_active: boolean;
  token_preview: string | null;
}

type ReportSubscriptionKey =
  | "daily_report_enabled"
  | "weekly_report_enabled"
  | "monthly_report_enabled";

const REPORT_SUBSCRIPTIONS: Array<{
  key: ReportSubscriptionKey;
  title: string;
  description: string;
}> = [
  {
    key: "daily_report_enabled",
    title: "日报邮件",
    description: "每天接收前一日重点事件、风险变化与处置摘要。",
  },
  {
    key: "weekly_report_enabled",
    title: "周报邮件",
    description: "每周接收趋势回顾、重点事件演进与学院相关分析。",
  },
  {
    key: "monthly_report_enabled",
    title: "月报邮件",
    description: "每月接收长期趋势、事件复盘与风险结构总结。",
  },
];

function SettingsPage() {
  const queryClient = useQueryClient();
  const [nickname, setNickname] = useState("");
  const [email, setEmail] = useState("");
  const [reportSubscriptions, setReportSubscriptions] = useState<
    Record<ReportSubscriptionKey, boolean>
  >({
    daily_report_enabled: true,
    weekly_report_enabled: true,
    monthly_report_enabled: true,
  });
  const [savingSubscriptions, setSavingSubscriptions] = useState(false);
  const [subscriptionsHydrated, setSubscriptionsHydrated] = useState(false);
  const [creatingUser, setCreatingUser] = useState(false);
  const [createdToken, setCreatedToken] = useState<string | null>(null);

  const { data: me } = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const { data: users, refetch: refetchUsers } = useQuery({
    queryKey: ["users"],
    queryFn: () => request<ManagedUser[]>("/api/v1/users/list"),
    enabled: me?.role === "admin",
  });

  useEffect(() => {
    if (me) {
      setNickname(me.nickname || "");
      setEmail(me.email || "");
      setReportSubscriptions({
        daily_report_enabled: me.daily_report_enabled !== false,
        weekly_report_enabled: me.weekly_report_enabled !== false,
        monthly_report_enabled: me.monthly_report_enabled !== false,
      });
      setSubscriptionsHydrated(true);
    }
  }, [me]);

  const handleSaveProfile = async () => {
    await updateMe({ nickname, email });
    message.success("资料已更新");
    queryClient.invalidateQueries({ queryKey: ["me"] });
  };

  const handleSaveSubscriptions = async () => {
    setSavingSubscriptions(true);
    try {
      await updateMe(reportSubscriptions);
      message.success("邮件订阅已更新");
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "订阅设置保存失败");
    } finally {
      setSavingSubscriptions(false);
    }
  };

  const handleCreateUser = async () => {
    setCreatingUser(true);
    try {
      const data = await request<{ id: number; token: string }>(
        "/api/v1/users/create?role=viewer", { method: "POST" },
      );
      setCreatedToken(data.token);
      await refetchUsers();
      try {
        await navigator.clipboard.writeText(data.token);
        message.success("Token 已创建并复制到剪贴板");
      } catch {
        message.success("Token 已创建，请在弹窗中手动复制");
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Token 创建失败");
    } finally {
      setCreatingUser(false);
    }
  };

  const handleCopyToken = async () => {
    if (!createdToken) return;
    try {
      await navigator.clipboard.writeText(createdToken);
      message.success("Token 已复制");
    } catch {
      message.error("自动复制失败，请选中文本手动复制");
    }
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
            <Text type="secondary">邮箱（接收告警与已订阅的报告）</Text>
            <Input value={email} onChange={e => setEmail(e.target.value)} placeholder="输入接收邮件的邮箱" />
          </div>
          <Button type="primary" onClick={handleSaveProfile}>保存</Button>
        </Space>
      </Card>

      {subscriptionsHydrated && (
        me?.role === "admin" || me?.role === "analyst"
      ) && (
        <Card title="邮件订阅" style={{ marginBottom: 16 }}>
          <Text type="secondary">
            关闭后报告仍会照常生成并保存在报告中心；风险告警邮件不受这些开关影响。
          </Text>
          <List
            style={{ marginTop: 8 }}
            dataSource={REPORT_SUBSCRIPTIONS}
            renderItem={item => (
              <List.Item
                actions={[
                  <Switch
                    key={item.key}
                    aria-label={item.title}
                    checked={reportSubscriptions[item.key]}
                    onChange={checked => setReportSubscriptions(current => ({
                      ...current,
                      [item.key]: checked,
                    }))}
                  />,
                ]}
              >
                <List.Item.Meta
                  title={item.title}
                  description={item.description}
                />
              </List.Item>
            )}
          />
          <Button
            type="primary"
            loading={savingSubscriptions}
            onClick={handleSaveSubscriptions}
          >
            保存订阅设置
          </Button>
        </Card>
      )}

      {/* 管理员: 用户管理 */}
      {me?.role === "admin" && (
        <Card
          title="用户管理"
          extra={(
            <Button
              icon={<PlusOutlined />}
              loading={creatingUser}
              onClick={handleCreateUser}
            >
              生成 Token
            </Button>
          )}
        >
          <List
            dataSource={users || []}
            renderItem={(u: ManagedUser) => (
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
                      <Text type="secondary">Token 标识：</Text>
                      <Text style={{ fontSize: 12, fontFamily: "monospace" }}>
                        {u.token_preview || "未记录"}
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

      <Modal
        title="Token 创建成功"
        open={createdToken !== null}
        closable={false}
        maskClosable={false}
        keyboard={false}
        footer={[
          <Button key="copy" type="primary" onClick={handleCopyToken}>
            复制 Token
          </Button>,
          <Button key="close" onClick={() => setCreatedToken(null)}>
            我已保存
          </Button>,
        ]}
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Text type="warning">
            Token 只显示这一次，关闭前请妥善保存。
          </Text>
          <Input.TextArea
            value={createdToken || ""}
            readOnly
            autoSize={{ minRows: 2, maxRows: 4 }}
            style={{ fontFamily: "monospace", wordBreak: "break-all" }}
          />
        </Space>
      </Modal>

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
