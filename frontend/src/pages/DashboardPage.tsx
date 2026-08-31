/**
 * 全校态势总览 — 低值守运行状态、待办、重点事件和上游热榜。
 * Author: Rahab
 */

import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Card, Empty, Skeleton, Space, Statistic, Tag, Typography } from "antd";
import { CheckCircleOutlined, ClockCircleOutlined, FireOutlined, RadarChartOutlined, SafetyCertificateOutlined, WarningOutlined } from "@ant-design/icons";
import LineChart from "../components/LineChart";
import dayjs from "dayjs";
import { Link } from "react-router-dom";

import { fetchDashboardSummary, fetchEventAlerts, fetchEvents, fetchHotRanking, fetchSystemHealth } from "../api/client";

const { Paragraph, Text, Title } = Typography;
const riskLabel: Record<string, string> = {
  critical: "严重",
  high: "高风险",
  medium: "关注",
  low: "低风险",
  none: "常规",
};

export default function DashboardPage() {
  const summary = useQuery({
    queryKey: ["dashboard", "week"],
    queryFn: () => fetchDashboardSummary("week"),
    refetchInterval: 60_000,
  });
  const health = useQuery({
    queryKey: ["dashboard", "system-health"],
    queryFn: fetchSystemHealth,
    refetchInterval: 60_000,
  });
  const attention = useQuery({
    queryKey: ["event-alerts", "dashboard-attention"],
    queryFn: () => fetchEventAlerts({
      attention_only: true,
      college_only: false,
      page: 1,
      page_size: 5,
    }),
    refetchInterval: 60_000,
  });
  const criticalAttention = useQuery({
    queryKey: ["event-alerts", "dashboard-critical"],
    queryFn: () => fetchEventAlerts({
      attention_only: true,
      college_only: false,
      severity: "critical",
      page: 1,
      page_size: 1,
    }),
    refetchInterval: 60_000,
  });
  const events = useQuery({
    queryKey: ["events", "dashboard-school-attention"],
    queryFn: () => fetchEvents({ attention_only: true, college_only: false, page: 1, page_size: 6 }),
    refetchInterval: 60_000,
  });
  const hotRanking = useQuery({
    queryKey: ["dashboard", "hot-ranking"],
    queryFn: fetchHotRanking,
    refetchInterval: 60_000,
  });

  if (summary.isLoading) return <Skeleton active paragraph={{ rows: 12 }} />;
  if (summary.isError || !summary.data) {
    return <Alert type="error" showIcon message="态势数据加载失败"
      action={<Button onClick={() => summary.refetch()}>重新加载</Button>} />;
  }

  const data = summary.data;
  const attentionCount = attention.data?.total || 0;
  const criticalCount = criticalAttention.data?.total || 0;
  const crawlMinutesAgo = data.last_crawl_time
    ? dayjs().diff(dayjs(data.last_crawl_time), "minute")
    : null;
  const collectionHealthy = health.data
    ? health.data.status === "healthy" || health.data.status === "running"
    : crawlMinutesAgo !== null && crawlMinutesAgo <= 30;
  const collectionLabel = health.data?.status === "running"
    ? "正在自动采集"
    : collectionHealthy ? "自动巡检正常" : "等待自动恢复";
  const backupHealthy = health.data?.backup
    ? health.data.backup.status === "healthy"
    : true;
  const trendOption = {
    animationDuration: 450,
    tooltip: { trigger: "axis" as const },
    grid: { left: 38, right: 16, top: 24, bottom: 32 },
    xAxis: {
      type: "category" as const,
      boundaryGap: false,
      data: data.daily_trend.map((item) => item.date.slice(5)),
      axisLine: { lineStyle: { color: "#dbe4e8" } },
      axisLabel: { color: "#607586" },
    },
    yAxis: {
      type: "value" as const,
      minInterval: 1,
      splitLine: { lineStyle: { color: "#f1f5f9" } },
      axisLabel: { color: "#607586" },
    },
    series: [{
      type: "line" as const,
      smooth: 0.35,
      showSymbol: false,
      lineStyle: { color: "#087e8b", width: 3 },
      areaStyle: { color: "rgba(8,126,139,0.10)" },
      data: data.daily_trend.map((item) => item.count),
    }],
  };

  return (
    <section className="workspace-page" aria-labelledby="situation-title">
      <header className="page-heading">
        <div>
          <Text className="page-eyebrow">CAMPUS SITUATION · 全校态势</Text>
          <Title id="situation-title" level={2}>态势总览</Title>
          <Paragraph>系统持续完成采集、事件归并和风险分级，你只需查看少量异常。</Paragraph>
        </div>
        <Tag color={collectionHealthy ? "success" : "warning"}
          icon={collectionHealthy ? <CheckCircleOutlined /> : <ClockCircleOutlined />}>
          {collectionLabel}
        </Tag>
      </header>

      {health.data?.status === "degraded" && (
        <Alert
          type="warning"
          showIcon
          message="自动采集暂时降级"
          description={[
            `连续异常 ${health.data.consecutive_failures} 次。`,
            health.data.last_error ? `最近原因：${health.data.last_error}。` : "",
            health.data.circuit.retry_at
              ? `系统将在 ${dayjs(health.data.circuit.retry_at).format("MM-DD HH:mm")} 后自动重试。`
              : "系统会按既定周期自动重试。",
          ].filter(Boolean).join(" ")}
        />
      )}

      {!backupHealthy && health.data?.backup && (
        <Alert
          type="warning"
          showIcon
          message="数据库备份尚未就绪"
          description={health.data.backup.latest_backup_at
            ? `最近备份未通过完整性或新鲜度检查：${dayjs(health.data.backup.latest_backup_at).format("MM-DD HH:mm")}。系统将在每天 03:30 自动重试。`
            : "尚未发现可校验备份，系统将在每天 03:30 自动创建，无需人工触发。"}
        />
      )}

      <div className="situation-brief" data-attention={attentionCount > 0}>
        <div className="situation-brief__icon" aria-hidden="true">
          {attentionCount > 0 ? <WarningOutlined /> : <SafetyCertificateOutlined />}
        </div>
        <div>
          <Text className="page-eyebrow">当前结论</Text>
          <Title level={3}>{attentionCount > 0 ? `有 ${attentionCount} 个事件建议查看` : "当前无需持续值守"}</Title>
          <Paragraph>
            {attentionCount > 0
              ? `其中 ${criticalCount} 个需要尽快决策，其余高风险事件可择时复核。`
              : "中低风险变化正在自动记录；出现风险升级时，系统会合并证据后通知。"}
          </Paragraph>
        </div>
        {attentionCount > 0 && <Link to="/alerts"><Button type="primary">查看待办</Button></Link>}
      </div>

      <div className="situation-stats" aria-label="本周概况">
        <Statistic title="需要人工查看" value={attentionCount} prefix={<RadarChartOutlined />} />
        <Statistic title="信科院相关帖子" value={data.xinke_period} suffix={` / ${data.period_posts}`} />
        <Statistic title="全校重点事件" value={events.data?.total || 0} prefix={<FireOutlined />} />
        <Statistic title="最近采集" value={data.last_crawl_time ? dayjs(data.last_crawl_time).format("HH:mm") : "等待"} />
      </div>

      <div className="situation-grid">
        <Card title="近七日信息量" className="situation-trend">
          {data.daily_trend.length
            ? <LineChart option={trendOption} style={{ height: 270 }} />
            : <Empty description="暂无趋势数据" />}
        </Card>
        <Card title="需要关注" extra={<Link to="/alerts">全部记录</Link>}>
          {attention.isLoading ? <Skeleton active paragraph={{ rows: 5 }} />
            : attention.isError ? <Alert type="warning" showIcon message="告警摘要暂不可用" />
              : attention.data?.items.length ? (
                <div className="attention-compact-list">
                  {attention.data.items.map((item) => (
                    <Link to={`/events/${item.event_id}`} className="attention-compact-item" key={item.id}>
                      <Tag color={item.severity === "critical" ? "red" : "volcano"}>
                        {riskLabel[item.severity]}
                      </Tag>
                      <span>{item.event_title}</span>
                      <Text type="secondary">{item.evidence_count} 条证据</Text>
                    </Link>
                  ))}
                </div>
              ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="无需人工处理" />}
        </Card>
      </div>

      <div className="situation-grid">
        <Card title="全校重点事件" extra={<Link to="/events">进入事件中心</Link>}>
          {events.isLoading ? <Skeleton active paragraph={{ rows: 6 }} />
            : events.isError ? <Alert type="warning" showIcon message="重点事件暂不可用" />
              : events.data?.items.length ? (
                <div className="college-event-list">
                  {events.data.items.map((event) => (
                    <Link to={`/events/${event.id}`} className="college-event-row" key={event.id}>
                      <div>
                        <Space wrap size={6}>
                          <Tag color={event.risk_level === "critical" ? "red" : event.risk_level === "high" ? "volcano" : "blue"}>
                            {riskLabel[event.risk_level]}
                          </Tag>
                          {event.college_relevance >= 0.5 && <Tag color="cyan">信科院</Tag>}
                          {event.burst_score >= 2 && <Tag color="orange">正在升温</Tag>}
                        </Space>
                        <Title level={5}>{event.title}</Title>
                        <Text type="secondary" ellipsis>{event.summary || "系统正在形成事件摘要"}</Text>
                      </div>
                      <div className="college-event-row__metrics">
                        <Text>热度 {event.heat_score.toFixed(1)}</Text>
                        <Text type="secondary">{dayjs(event.last_activity_at).format("MM-DD HH:mm")}</Text>
                      </div>
                    </Link>
                  ))}
                </div>
              ) : <Empty description="尚未形成全校重点事件" />}
        </Card>

        <Card title="校圈实时热榜" extra={hotRanking.data?.snapshot_time
          ? <Text type="secondary">{dayjs(hotRanking.data.snapshot_time).format("HH:mm 更新")}</Text>
          : null}>
          {hotRanking.isLoading ? <Skeleton active paragraph={{ rows: 6 }} />
            : hotRanking.isError ? <Alert type="warning" showIcon message="热榜暂不可用" />
              : hotRanking.data?.items.length ? (
                <div className="attention-compact-list">
                  {hotRanking.data.items.map((item) => {
                    const content = (
                      <>
                        <Tag color={item.rank <= 3 ? "volcano" : "default"}>#{item.rank}</Tag>
                        <span>{item.title}</span>
                        <Space size={4} wrap>
                          {item.is_xinke_relevant && <Tag color="cyan">信科院</Tag>}
                          {item.risk_level !== "none" && <Tag color="gold">{riskLabel[item.risk_level]}</Tag>}
                          <Text type="secondary">热度 {Math.round(item.hot_score || 0)}</Text>
                        </Space>
                      </>
                    );
                    return item.post_id
                      ? <Link to={`/posts/${item.post_id}`} className="attention-compact-item" key={`${item.rank}-${item.post_id}`}>{content}</Link>
                      : <div className="attention-compact-item" key={`${item.rank}-${item.title}`}>{content}</div>;
                  })}
                </div>
              ) : <Empty description="尚未获取到实时热榜" />}
        </Card>
      </div>
    </section>
  );
}
