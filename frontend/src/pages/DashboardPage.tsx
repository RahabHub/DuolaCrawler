/**
 * 仪表盘 — 舆情监控大屏风格。
 * Author: Rahab
 */

import { useQuery } from "@tanstack/react-query";
import { Card, Col, Row, Statistic, Tag, Typography, Skeleton, List, Grid, Space, Empty } from "antd";
import {
  WarningOutlined, FileTextOutlined, RiseOutlined, CheckCircleOutlined,
  CloseCircleOutlined, FireOutlined, MessageOutlined, LikeOutlined,
} from "@ant-design/icons";
import ReactECharts from "echarts-for-react";
import dayjs from "dayjs";
import { fetchDashboardSummary, fetchWordCloud, request } from "../api/client";
import WordCloud from "../components/WordCloud";

const { Text, Title } = Typography;
const { useBreakpoint } = Grid;

const sentimentColors: Record<string, string> = {
  positive: "#16a34a", negative: "#e74c3c", neutral: "#64748b", urgent: "#dc2626", unknown: "#94a3b8",
};
const CHART_PRIMARY = "#1a56db";
const CHART_BORDER = "#e2e8f0";
const CHART_BORDER_LIGHT = "#f1f5f9";
const CHART_TEXT = "#64748b";
const CHART_TEXT_LIGHT = "#94a3b8";
const sentimentNames: Record<string, string> = {
  positive: "正面", negative: "负面", neutral: "中性", urgent: "紧急", unknown: "未分析",
};

function DashboardPage() {
  const screens = useBreakpoint();
  const { data, isLoading } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => fetchDashboardSummary("week"),
    refetchInterval: 60000,
  });
  const { data: wordCloudData } = useQuery({
    queryKey: ["wordcloud"],
    queryFn: () => fetchWordCloud(7),
  });

  if (isLoading || !data) return <Skeleton active paragraph={{ rows: 6 }} />;

  const total = data.total_posts || 1;
  const positive = data.sentiment_distribution?.positive || 0;
  const negative = data.sentiment_distribution?.negative || 0;
  const analyzed = Math.max(total - (data.sentiment_distribution?.unknown || 0), 1);
  const positiveRate = Math.round(positive / analyzed * 100);
  const negativeRate = Math.round(negative / analyzed * 100);
  const hasAlerts = data.high_alerts > 0;

  // 情感饼图
  const sentimentData = Object.entries(data.sentiment_distribution || {})
    .filter(([k]) => k !== "unknown")
    .map(([name, value]) => ({
      name: sentimentNames[name] || name, value,
      itemStyle: { color: sentimentColors[name] || "#d9d9d9" },
    }));

  const pieOption = {
    tooltip: { trigger: "item" as const, formatter: "{b}: {c} 条 ({d}%)" },
    legend: { bottom: 0, textStyle: { fontSize: 11, color: CHART_TEXT } },
    series: [{
      type: "pie" as const, radius: ["45%", "72%"], center: ["50%", "43%"],
      itemStyle: { borderRadius: 4, borderColor: "#fff", borderWidth: 2 },
      label: { show: false }, data: sentimentData,
    }],
  };

  // 每日趋势
  const trendData = data.daily_trend || [];
  const trendOption = {
    tooltip: {
      trigger: "axis" as const,
      backgroundColor: "#fff",
      borderColor: CHART_BORDER,
      textStyle: { color: "#0f172a" },
    },
    grid: { left: 36, right: 10, top: 10, bottom: 24 },
    xAxis: {
      type: "category" as const,
      data: trendData.map((d: any) => d.date.slice(5)),
      axisLabel: { fontSize: 10, color: CHART_TEXT_LIGHT },
      axisLine: { lineStyle: { color: CHART_BORDER } },
    },
    yAxis: {
      type: "value" as const, minInterval: 1,
      axisLabel: { fontSize: 10, color: CHART_TEXT_LIGHT },
      splitLine: { lineStyle: { color: CHART_BORDER_LIGHT } },
    },
    series: [{
      type: "bar" as const, data: trendData.map((d: any) => d.count),
      itemStyle: {
        color: CHART_PRIMARY, borderRadius: [6, 6, 0, 0], opacity: 0.85,
      },
      barMaxWidth: 28,
      emphasis: { itemStyle: { opacity: 1 } },
    }],
  };

  const wordCloudWords = (wordCloudData || []).slice(0, 50);

  return (
    <div>
      {/* 页面标题 */}
      <div style={{ marginBottom: 24 }}>
        <Title level={screens.xs ? 4 : 3} style={{ margin: 0 }}>
          舆情仪表盘
        </Title>
        <Text type="secondary" style={{ fontSize: 13 }}>
          最后采集: {data.last_crawl_time ? dayjs(data.last_crawl_time).format("HH:mm:ss") : "—"}
        </Text>
      </div>

      {/* ── 第一行: KPI 概览 ── */}
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        <Col xs={12} sm={6}>
          <div className="stat-card">
            <Statistic title="本周帖子" value={data.period_posts} prefix={<FileTextOutlined />}
              suffix={<Text type="secondary" style={{ fontSize: 13 }}>/ {total}</Text>} />
          </div>
        </Col>
        <Col xs={12} sm={6}>
          <div className="stat-card">
            <Statistic title="信科院相关" value={data.xinke_posts} prefix={<RiseOutlined />}
              valueStyle={{ color: data.xinke_posts > 0 ? "var(--color-primary)" : undefined }} />
          </div>
        </Col>
        <Col xs={12} sm={6}>
          <div className="stat-card" style={{ borderColor: hasAlerts ? "var(--color-risk-critical)" : undefined }}>
            <Statistic
              title="高危告警" value={data.high_alerts}
              prefix={hasAlerts ? <WarningOutlined style={{ color: "var(--color-risk-critical)" }} /> : <CheckCircleOutlined style={{ color: "var(--color-sentiment-positive)" }} />}
              valueStyle={{ color: hasAlerts ? "var(--color-risk-critical)" : "var(--color-sentiment-positive)" }}
            />
          </div>
        </Col>
        <Col xs={12} sm={6}>
          <div className="stat-card">
            <Statistic
              title="正负面比" value={negative > 0 ? `${positiveRate}:${negativeRate}` : "—"}
              prefix={positiveRate >= 50 ? <CheckCircleOutlined style={{ color: "var(--color-sentiment-positive)" }} /> : <CloseCircleOutlined style={{ color: "var(--color-sentiment-negative)" }} />}
            />
          </div>
        </Col>
      </Row>

      {/* ── 第二行: 趋势图 + 情感饼图 ── */}
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        <Col xs={24} lg={14}>
          <Card title="每日帖子趋势" size="small">
            {trendData.length > 0
              ? <ReactECharts option={trendOption} style={{ height: 220 }} />
              : <Empty description="暂无趋势数据" />}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="情感分布 (本周)" size="small">
            {sentimentData.length > 0
              ? <ReactECharts option={pieOption} style={{ height: 220 }} />
              : <Empty description="暂无情感数据" />}
          </Card>
        </Col>
      </Row>

      {/* ── 第三行: 词云 + 热榜 ── */}
      <Row gutter={[12, 12]}>
        <Col xs={24} lg={12}>
          <Card title="热词云图" size="small">
            {wordCloudWords.length > 0
              ? <WordCloud words={wordCloudWords.map(w => ({ text: w.word, value: w.count }))} height={240} />
              : <Empty description="暂无足够数据" />}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card
            title={<Space><FireOutlined style={{ color: "var(--color-risk-high)" }} />实时热榜 Top10</Space>}
            size="small" style={{ maxHeight: 350, overflow: "auto" }}
          >
            <DashboardHotPosts />
          </Card>
        </Col>
      </Row>
    </div>
  );
}

function DashboardHotPosts() {
  const screens = Grid.useBreakpoint();
  const { data, isLoading } = useQuery({
    queryKey: ["hot-posts"],
    queryFn: () => request<any[]>("/api/v1/dashboard/hot-posts?limit=10"),
  });

  if (isLoading) return <Skeleton active paragraph={{ rows: 5 }} />;
  if (!data || data.length === 0) return <Empty description="暂无数据" />;

  return (
    <List
      size="small"
      dataSource={data}
      renderItem={(item: any, idx: number) => (
        <List.Item style={{ padding: "6px 0", borderBottom: "1px solid var(--color-border-light)" }}>
          <Space style={{ width: "100%", justifyContent: "space-between" }}>
            <Space size={4}>
              <span style={{
                display: "inline-flex", alignItems: "center", justifyContent: "center",
                width: 22, height: 22, borderRadius: 4,
                background: idx < 3 ? (idx === 0 ? "var(--color-risk-critical)" : idx === 1 ? "var(--color-risk-high)" : "var(--color-risk-medium)") : "var(--color-app-bg)",
                color: idx < 3 ? "#fff" : "var(--color-text-tertiary)",
                fontSize: 12, fontWeight: 600,
              }}>
                {idx + 1}
              </span>
              <Text ellipsis style={{ maxWidth: screens.xs ? 160 : 260, fontSize: 13 }}>
                {item.name?.slice(0, 50)}
              </Text>
            </Space>
            <Space size={10} style={{ flexShrink: 0 }}>
              <Text type="secondary" style={{ fontSize: 12 }}><FireOutlined /> {item.hot}</Text>
              <Text type="secondary" style={{ fontSize: 12 }}><MessageOutlined /> {item.commentsum}</Text>
              <Text type="secondary" style={{ fontSize: 12 }}><LikeOutlined /> {item.zansum}</Text>
            </Space>
          </Space>
        </List.Item>
      )}
    />
  );
}

export default DashboardPage;
