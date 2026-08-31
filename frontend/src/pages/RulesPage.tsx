/**
 * 我的监测规则 — 创建、编辑、删除、查看触发历史。
 * Author: Rahab
 */

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Button, Input, Typography, Space, Tag, List, Switch,
  Modal, Form, Select, Empty, Skeleton, Popconfirm, message, Grid,
} from "antd";
import {
  PlusOutlined, EditOutlined, DeleteOutlined, HistoryOutlined,
  BellOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import { fetchMyRules, createRule, updateRule, deleteRule, fetchRuleMatches } from "../api/client";
import type { MonitorRule } from "../api/client";

const { Text, Title, Paragraph } = Typography;
const { TextArea } = Input;
const { useBreakpoint } = Grid;

const severityColors: Record<string, string> = {
  critical: "#dc2626", high: "#ea580c", medium: "#ca8a04", low: "#2563eb",
};

function RulesPage() {
  const screens = useBreakpoint();
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<MonitorRule | null>(null);
  const [historyRuleId, setHistoryRuleId] = useState<number | null>(null);
  const [updatingRuleId, setUpdatingRuleId] = useState<number | null>(null);

  const { data: rules, isLoading } = useQuery({
    queryKey: ["my-rules"],
    queryFn: fetchMyRules,
  });

  const { data: matchHistory } = useQuery({
    queryKey: ["rule-matches", historyRuleId],
    queryFn: () => fetchRuleMatches(historyRuleId!),
    enabled: !!historyRuleId,
  });
  const historyItems = matchHistory?.items ?? [];

  const openCreate = () => {
    setEditingRule(null);
    setModalOpen(true);
  };

  const openEdit = (rule: MonitorRule) => {
    setEditingRule(rule);
    setModalOpen(true);
  };

  const handleSave = async (values: any) => {
    try {
      if (editingRule) {
        await updateRule(editingRule.id, values);
        message.success("规则已更新");
      } else {
        await createRule(values);
        message.success("规则已创建");
      }
      setModalOpen(false);
      setEditingRule(null);
      await queryClient.refetchQueries({ queryKey: ["my-rules"], type: "active" });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "规则保存失败");
      throw error;
    }
  };

  const handleToggle = async (rule: any, enabled: boolean) => {
    setUpdatingRuleId(rule.id);
    try {
      await updateRule(rule.id, { is_enabled: enabled });
      await queryClient.invalidateQueries({ queryKey: ["my-rules"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "规则状态更新失败");
    } finally {
      setUpdatingRuleId(null);
    }
  };

  const handleDelete = async (ruleId: number) => {
    setUpdatingRuleId(ruleId);
    try {
      await deleteRule(ruleId);
      message.success("规则已删除");
      await queryClient.invalidateQueries({ queryKey: ["my-rules"] });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "规则删除失败");
    } finally {
      setUpdatingRuleId(null);
    }
  };

  return (
    <div style={{ maxWidth: 800, margin: "0 auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <Title level={screens.xs ? 4 : 3} style={{ margin: 0 }}>
          <BellOutlined /> 我的监测规则
        </Title>
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
          创建规则
        </Button>
      </div>

      {isLoading ? (
        <Skeleton active paragraph={{ rows: 3 }} />
      ) : rules && rules.length > 0 ? (
        <List
          dataSource={rules}
          renderItem={(rule: any) => (
            <Card style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <div style={{ flex: 1 }}>
                  <Space>
                    <Switch size="small" checked={rule.is_enabled}
                      loading={updatingRuleId === rule.id}
                      onChange={(v) => handleToggle(rule, v)} />
                    <Text strong>{rule.name}</Text>
                    <Tag color={severityColors[rule.severity]}>{rule.severity}</Tag>
                  </Space>
                  {rule.description && (
                    <Paragraph type="secondary" style={{ margin: "8px 0 4px" }}>{rule.description}</Paragraph>
                  )}
                  <Space size={4} wrap>
                    {rule.keywords?.map((kw: string) => (
                      <Tag key={kw} color="blue">{kw}</Tag>
                    ))}
                    {rule.semantic_rule && (
                      <Tag color="purple">AI: {rule.semantic_rule?.slice(0, 40)}</Tag>
                    )}
                  </Space>
                  <div style={{ marginTop: 4 }}>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      创建于 {dayjs(rule.created_at).format("YYYY-MM-DD HH:mm")}
                    </Text>
                  </div>
                </div>
                <Space>
                  <Button size="small" icon={<HistoryOutlined />}
                    onClick={() => setHistoryRuleId(rule.id)}>历史</Button>
                  <Button size="small" icon={<EditOutlined />}
                    onClick={() => openEdit(rule)}>编辑</Button>
                  <Popconfirm title="确定删除?" onConfirm={() => handleDelete(rule.id)}>
                    <Button size="small" danger icon={<DeleteOutlined />}
                      loading={updatingRuleId === rule.id}
                      aria-label={`删除规则 ${rule.name}`} />
                  </Popconfirm>
                </Space>
              </div>
            </Card>
          )}
        />
      ) : (
        <Empty description="还没有创建任何监测规则">
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>
            创建第一条规则
          </Button>
        </Empty>
      )}

      {/* 创建/编辑弹窗 */}
      <RuleFormModal
        open={modalOpen}
        editingRule={editingRule}
        onCancel={() => { setModalOpen(false); setEditingRule(null); }}
        onSave={handleSave}
      />

      {/* 触发历史弹窗 */}
      <Modal
        title="规则触发历史"
        open={!!historyRuleId}
        onCancel={() => setHistoryRuleId(null)}
        footer={null}
        width={700}
      >
        {historyItems.length > 0 ? (
          <List
            dataSource={historyItems}
            renderItem={(m: any) => (
              <List.Item>
                <List.Item.Meta
                  title={
                    <Space>
                      <Text>帖子 #{m.post_id}</Text>
                      <Text type="secondary">{dayjs(m.triggered_at).format("MM-DD HH:mm")}</Text>
                    </Space>
                  }
                  description={
                    <div>
                      {m.post_name && <Text ellipsis>{m.post_name}</Text>}
                      {m.matched_keywords?.length > 0 && (
                        <div style={{ marginTop: 4 }}>
                          {m.matched_keywords.map((kw: string) => (
                            <Tag key={kw} color="orange">{kw}</Tag>
                          ))}
                        </div>
                      )}
                    </div>
                  }
                />
              </List.Item>
            )}
          />
        ) : (
          <Empty description="暂无触发记录" />
        )}
      </Modal>
    </div>
  );
}

/** 规则编辑表单弹窗 */
function RuleFormModal({ open, editingRule, onCancel, onSave }: {
  open: boolean;
  editingRule: MonitorRule | null;
  onCancel: () => void;
  onSave: (v: Record<string, string>) => Promise<void>;
}) {
  const [form] = Form.useForm();
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    form.setFieldsValue(editingRule ? {
      name: editingRule.name,
      description: editingRule.description || "",
      keywords: editingRule.keywords?.join(", ") || "",
      semantic_rule: editingRule.semantic_rule || "",
      severity: editingRule.severity || "medium",
    } : {
      name: "",
      description: "",
      keywords: "",
      semantic_rule: "",
      severity: "medium",
    });
  }, [editingRule, form, open]);

  const handleOk = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      await onSave(values);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={editingRule ? "编辑规则" : "创建规则"}
      open={open}
      onOk={handleOk}
      onCancel={onCancel}
      confirmLoading={saving}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        preserve={false}
      >
        <Form.Item name="name" label="规则名称" rules={[{ required: true, message: "请输入规则名称" }]}>
          <Input placeholder="例如: 信科院投诉监控" />
        </Form.Item>
        <Form.Item name="description" label="描述">
          <TextArea rows={2} placeholder="例如: 请重点关注辱骂信科院辅导员以及学院管理问题的帖子" />
        </Form.Item>
        <Form.Item name="keywords" label="关键词 (逗号分隔)">
          <Input placeholder="辅导员, 老师, 教学事故, 不公平" />
        </Form.Item>
        <Form.Item name="semantic_rule" label="AI 语义规则">
          <TextArea rows={2} placeholder="用自然语言描述检测意图，例如: 请重点留意辱骂信科院辅导员的帖子" />
        </Form.Item>
        <Paragraph type="secondary" style={{ marginTop: -12 }}>
          填写 AI 语义规则后，关键词只负责筛选候选帖子；只有内容确实符合上述目的时才会告警。
        </Paragraph>
        <Form.Item name="severity" label="严重程度">
          <Select
            options={[
              { label: "严重", value: "critical" }, { label: "高", value: "high" },
              { label: "中", value: "medium" }, { label: "低", value: "low" },
            ]}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export default RulesPage;
