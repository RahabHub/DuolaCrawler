/**
 * 事件级告警卡片。
 * Author: Rahab
 */

import { CheckOutlined, EyeOutlined, FileSearchOutlined, StopOutlined } from "@ant-design/icons";
import { Button, Popconfirm, Progress, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { Link } from "react-router-dom";

import type { EventAlertItem } from "../api/client";
import { classifyEventAlert } from "../features/operations";

const { Paragraph, Text, Title } = Typography;
const severityLabel: Record<string, string> = {
  critical: "严重 · 需要决策",
  high: "高风险 · 建议复核",
  medium: "中风险 · 自动监测",
  low: "低风险 · 自动记录",
};
const statusLabel: Record<string, string> = {
  new: "尚未查看",
  acknowledged: "持续关注",
  resolved: "已经结束",
  false_positive: "已标记误报",
};

interface Props {
  alert: EventAlertItem;
  busy: boolean;
  canManage: boolean;
  onStatusChange: (alertId: number, status: string) => void;
}

export default function EventAlertCard({ alert, busy, canManage, onStatusChange }: Props) {
  const workload = classifyEventAlert(alert);
  return (
    <article className="alert-work-item" data-workload={workload}>
      <div className="alert-work-item__signal" aria-hidden="true" />
      <div className="alert-work-item__content">
        <Space wrap size={6}>
          <Tag color={alert.severity === "critical" ? "red" : "volcano"}>
            {severityLabel[alert.severity] || alert.severity}
          </Tag>
          <Tag>{statusLabel[alert.status] || alert.status}</Tag>
          {alert.college_relevance >= 0.5 && <Tag color="cyan">信科院相关</Tag>}
        </Space>
        <Title level={4}>{alert.event_title}</Title>
        <Paragraph ellipsis={{ rows: 2 }}>
          {alert.event_summary || "系统正在汇总该事件的上下文和变化。"}
        </Paragraph>
        <div className="alert-work-item__facts">
          <Text type="secondary">风险 {Math.round(alert.risk_score * 100)}%</Text>
          <Text type="secondary">{alert.evidence_count} 条证据</Text>
          <Text type="secondary">更新于 {dayjs(alert.last_updated_at).format("MM-DD HH:mm")}</Text>
          <Text type="secondary">{alert.owner_name || "无需专人认领"}</Text>
        </div>
        <Progress percent={Math.round(alert.risk_score * 100)} showInfo={false}
          strokeColor={alert.severity === "critical" ? "#dc2626" : "#ea580c"} size="small" />
      </div>
      <div className="alert-work-item__actions" aria-label="告警操作">
        <Link to={`/events/${alert.event_id}`}><Button icon={<FileSearchOutlined />}>查看事件</Button></Link>
        {canManage && alert.status === "new" && (
          <Button type="primary" icon={<EyeOutlined />} loading={busy}
            onClick={() => onStatusChange(alert.id, "acknowledged")}>持续关注</Button>
        )}
        {canManage && alert.status === "acknowledged" && (
          <Popconfirm title="确认该事件已无需继续处置？"
            onConfirm={() => onStatusChange(alert.id, "resolved")}>
            <Button icon={<CheckOutlined />} loading={busy}>标记结束</Button>
          </Popconfirm>
        )}
        {canManage && alert.status !== "false_positive" && (
          <Popconfirm title="将该事件标记为误报？"
            description="系统会保留证据和本次反馈，不会删除原始数据。"
            onConfirm={() => onStatusChange(alert.id, "false_positive")}>
            <Button type="text" icon={<StopOutlined />} loading={busy}>误报</Button>
          </Popconfirm>
        )}
      </div>
    </article>
  );
}
