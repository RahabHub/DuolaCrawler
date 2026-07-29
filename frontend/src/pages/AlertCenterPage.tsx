/**
 * 告警中心 — 告警列表、严重程度筛选、状态管理。
 * Author: Rahab
 */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Tag, Space, Typography, List, Select, Button, Skeleton, Empty, message,
} from "antd";
import dayjs from "dayjs";
import { fetchAlerts, request } from "../api/client";

const { Text } = Typography;

const severityColors: Record<string, string> = {
  critical: "#e74c3c", high: "#e67e22", medium: "#f1c40f", low: "#3498db",
};
const severityLabels: Record<string, string> = {
  critical: "严重", high: "高", medium: "中", low: "低",
};
const statusLabels: Record<string, string> = {
  new: "未处理", acknowledged: "已确认", resolved: "已解决", false_positive: "误报",
};

function AlertCenterPage() {
  const [status, setStatus] = useState<string>("new");
  const [severity, setSeverity] = useState<string>("");
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ["alerts", status, severity],
    queryFn: () => fetchAlerts({ status, severity, page: "1", page_size: "50" }),
    refetchInterval: 30000,
  });

  const handleUpdateStatus = async (alertId: number, newStatus: string) => {
    try {
      await request(`/api/v1/alerts/${alertId}?status=${newStatus}`, { method: "PUT" });
      message.success("状态已更新");
      queryClient.invalidateQueries({ queryKey: ["alerts"] });
    } catch {
      message.error("更新失败");
    }
  };

  return (
    <div>
      <Typography.Title level={3}>告警中心</Typography.Title>

      <Space style={{ marginBottom: 16 }}>
        <Select
          value={status}
          onChange={setStatus}
          style={{ width: 120 }}
          options={[
            { label: "未处理", value: "new" },
            { label: "已确认", value: "acknowledged" },
            { label: "已解决", value: "resolved" },
            { label: "全部", value: "" },
          ]}
        />
        <Select
          placeholder="严重程度"
          value={severity || undefined}
          onChange={(v) => setSeverity(v || "")}
          allowClear
          style={{ width: 120 }}
          options={[
            { label: "严重", value: "critical" },
            { label: "高", value: "high" },
            { label: "中", value: "medium" },
            { label: "低", value: "low" },
          ]}
        />
      </Space>

      {isLoading ? (
        <Skeleton active />
      ) : data && data.items.length > 0 ? (
        <List
          dataSource={data.items}
          renderItem={(alert: any) => (
            <Card style={{ marginBottom: 12 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <div style={{ flex: 1 }}>
                  <Space>
                    <Tag color={severityColors[alert.severity]}>
                      {severityLabels[alert.severity]}
                    </Tag>
                    <Tag>{statusLabels[alert.status]}</Tag>
                    {alert.email_sent && <Tag color="green">已发邮件</Tag>}
                  </Space>
                  <Text strong style={{ display: "block", marginTop: 8 }}>
                    {alert.title}
                  </Text>
                  {alert.post_title && (
                    <Text type="secondary" style={{ display: "block", marginTop: 4 }}>
                      帖子: {alert.post_title?.slice(0, 100)}
                    </Text>
                  )}
                  <Text type="secondary">
                    {dayjs(alert.triggered_at).format("MM-DD HH:mm")}
                    {alert.post_nickname ? ` · ${alert.post_nickname}` : ""}
                  </Text>
                </div>
                <Space>
                  {alert.status === "new" && (
                    <Button size="small" onClick={() => handleUpdateStatus(alert.id, "acknowledged")}>
                      确认
                    </Button>
                  )}
                  {(alert.status === "new" || alert.status === "acknowledged") && (
                    <Button size="small" onClick={() => handleUpdateStatus(alert.id, "resolved")}>
                      解决
                    </Button>
                  )}
                  <Button size="small" onClick={() => handleUpdateStatus(alert.id, "false_positive")}>
                    误报
                  </Button>
                </Space>
              </div>
            </Card>
          )}
        />
      ) : (
        <Empty description="暂无告警" />
      )}
    </div>
  );
}

export default AlertCenterPage;
