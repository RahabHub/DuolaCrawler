/**
 * 告警处置台 — 默认只展示真正需要人工介入的事件。
 * Author: Rahab
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Empty, Pagination, Segmented, Skeleton, Space, Statistic, Typography, message } from "antd";
import { CheckCircleOutlined, ClockCircleOutlined, RadarChartOutlined, SafetyCertificateOutlined } from "@ant-design/icons";
import { useSearchParams } from "react-router-dom";

import EventAlertCard from "../components/EventAlertCard";
import { fetchEventAlerts, fetchMe, updateEventAlert } from "../api/client";

const { Paragraph, Text, Title } = Typography;

export default function AlertCenterPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get("view") === "all" ? "all" : "attention";
  const page = Math.max(Number(searchParams.get("page")) || 1, 1);
  const [busyId, setBusyId] = useState<number | null>(null);
  const queryClient = useQueryClient();
  const userQuery = useQuery({ queryKey: ["me"], queryFn: fetchMe });
  const query = useQuery({
    queryKey: ["event-alerts", view, page],
    queryFn: () => fetchEventAlerts({
      attention_only: true,
      page,
      page_size: 20,
      ...(view === "all" ? { attention_only: false } : {}),
    }),
    refetchInterval: 60_000,
  });
  const criticalQuery = useQuery({
    queryKey: ["event-alerts", "critical-total"],
    queryFn: () => fetchEventAlerts({
      attention_only: true,
      severity: "critical",
      page: 1,
      page_size: 1,
    }),
    refetchInterval: 60_000,
  });
  const mutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) => {
      setBusyId(id);
      return updateEventAlert(id, { status });
    },
    onSuccess: async () => {
      message.success("处置状态已更新");
      await queryClient.invalidateQueries({ queryKey: ["event-alerts"] });
    },
    onError: (error: Error) => message.error(error.message || "更新失败"),
    onSettled: () => setBusyId(null),
  });
  const canManage = ["admin", "analyst"].includes(userQuery.data?.role || "");
  const criticalCount = criticalQuery.data?.total || 0;

  const setView = (nextView: string) => {
    setSearchParams(nextView === "all" ? { view: "all" } : {});
  };
  const setPage = (nextPage: number) => {
    const next = new URLSearchParams(searchParams);
    if (nextPage === 1) next.delete("page");
    else next.set("page", String(nextPage));
    setSearchParams(next);
  };

  return (
    <section className="workspace-page" aria-labelledby="alert-desk-title">
      <header className="page-heading">
        <div>
          <Text className="page-eyebrow">LOW-TOUCH OPERATIONS · 低值守运行</Text>
          <Title id="alert-desk-title" level={2}>告警处置台</Title>
          <Paragraph>系统自动监测普通变化，仅把严重或高风险且尚未结束的事件交给你。</Paragraph>
        </div>
        <Segmented value={view} onChange={setView} options={[
          { label: "需要关注", value: "attention" },
          { label: "全部记录", value: "all" },
        ]} />
      </header>

      <div className="operations-strip" aria-label="当前工作量">
        <Statistic title={view === "all" ? "全部告警记录" : "需要人工查看"} value={query.data?.total || 0} prefix={<ClockCircleOutlined />} />
        <Statistic title="需要立即决策" value={criticalCount} prefix={<RadarChartOutlined />} />
        <Statistic title="普通变化" value="自动处理" prefix={<SafetyCertificateOutlined />} />
        <Statistic title="巡检方式" value="每分钟刷新" prefix={<CheckCircleOutlined />} />
      </div>

      {!canManage && !userQuery.isLoading && (
        <Alert type="info" showIcon message="当前账号为只读模式"
          description="你可以查看事件和证据，处置状态由管理员或分析员更新。" />
      )}
      {query.isError && (
        <Alert type="error" showIcon message="告警队列加载失败"
          description="系统不会因此丢失告警记录，请稍后重试。"
          action={<Button onClick={() => query.refetch()}>重新加载</Button>} />
      )}

      <div className="alert-work-list" aria-live="polite">
        {query.isLoading ? (
          <Skeleton active paragraph={{ rows: 10 }} />
        ) : query.data?.items.length ? (
          query.data.items.map((alert) => (
            <EventAlertCard key={alert.id} alert={alert} canManage={canManage}
              busy={busyId === alert.id}
              onStatusChange={(id, status) => mutation.mutate({ id, status })} />
          ))
        ) : !query.isError ? (
          <Empty image={<CheckCircleOutlined className="empty-signal-icon" />}
            description={<Space direction="vertical" size={2}>
              <Text strong>当前不需要人工处理</Text>
              <Text type="secondary">系统会继续自动采集、归并和监测风险变化。</Text>
            </Space>} />
        ) : null}
      </div>
      {(query.data?.total || 0) > 20 && (
        <Pagination current={page} total={query.data?.total || 0} pageSize={20}
          showSizeChanger={false} onChange={setPage} />
      )}
    </section>
  );
}
