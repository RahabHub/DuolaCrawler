/**
 * 仪表盘 — KPI 卡片 + 趋势图 + 情感饼图 + 词云 + Top10 热榜。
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
  positive: "#52c41a", negative: "#e74c3c", neutral: "#1677ff", urgent: "#fa8c16", unknown: "#d9d9d9",
};
const sentimentNames: Record<string, string> = {
  positive: "正面", negative: "负面", neutral: "中性", urgent: "紧急", unknown: "未分析",
};

function DashboardPage() {
  const screens = useBreakpoint();
  const span = screens.xs ? 24 : screens.sm ? 12 : 6;

  const { data, isLoading } = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => fetchDashboardSummary("week"),
    refetchInterval: 60000,
  });

  const { data: wordCloudData } = useQuery({
    queryKey: ["wordcloud"],
    queryFn: () => fetchWordCloud(7),
  });

  if (isLoading || !data) return <Skeleton active />;

  const total = data.total_posts || 1;
  const positive = data.sentiment_distribution?.positive || 0;
  const negative = data.sentiment_distribution?.negative || 0;
  const analyzed = Math.max(total - (data.sentiment_distribution?.unknown || 0), 1);
  const positiveRate = Math.round(positive / analyzed * 100);
  const negativeRate = Math.round(negative / analyzed * 100);

  // 情感饼图 — 使用英文 key 匹配颜色
  const sentimentData = Object.entries(data.sentiment_distribution || {})
    .filter(([k]) => k !== "unknown")
    .map(([name, value]) => ({
      name: sentimentNames[name] || name,
      value,
      itemStyle: { color: sentimentColors[name] || "#d9d9d9" },
    }));

  const pieOption = {
    tooltip: { trigger: "item" as const, formatter: "{b}: {c} 条 ({d}%)" },
    legend: { bottom: 0, textStyle: { fontSize: 11 } },
    series: [{
      type: "pie" as const,
      radius: ["40%", "70%"],
      center: ["50%", "45%"],
      itemStyle: { borderRadius: 4, borderColor: "#fff", borderWidth: 2 },
      label: { show: false },
      data: sentimentData,
    }],
  };

  // 每日趋势
  const trendOption = {
    tooltip: { trigger: "axis" as const },
    grid: { left: 35, right: 10, top: 10, bottom: 20 },
    xAxis: {
      type: "category" as const,
      data: (data.daily_trend || []).map((d: any) => d.date.slice(5)),
      axisLabel: { fontSize: 10 },
    },
    yAxis: { type: "value" as const, minInterval: 1 },
    series: [{
      type: "bar" as const,
      data: (data.daily_trend || []).map((d: any) => d.count),
      itemStyle: { color: "#1677ff", borderRadius: [4, 4, 0, 0] },
      barMaxWidth: 32,
    }],
  };

  // 词云
  const wordCloudWords = (wordCloudData || []).slice(0, 60);

  return (
    <div>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
        <Title level={screens.xs ? 4 : 3} style={{ margin: 0 }}>仪表盘</Title>
        <Text type="secondary" style={{ fontSize: 12 }}>
          最后采集: {data.last_crawl_time ? dayjs(data.last_crawl_time).format("HH:mm:ss") : "—"}
        </Text>
      </div>

      {/* KPI 卡片 */}
      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        <Col span={span}>
          <Card size="small"><Statistic title="本周帖子" value={data.period_posts} prefix={<FileTextOutlined />} suffix={`/ 总计 ${total}`} /></Card>
        </Col>
        <Col span={span}>
          <Card size="small"><Statistic title="信科院相关" value={data.xinke_posts} prefix={<RiseOutlined />} /></Card>
        </Col>
        <Col span={span}>
          <Card size="small">
            <Statistic title="高危告警" value={data.high_alerts} prefix={<WarningOutlined />}
              styles={{ content: { color: data.high_alerts > 0 ? "#e74c3c" : "#52c41a" } }} />
          </Card>
        </Col>
        <Col span={span}>
          <Card size="small">
            <Statistic title="正负面比" value={negative > 0 ? `${positiveRate}:${negativeRate}` : "—"}
              prefix={positiveRate >= 50 ? <CheckCircleOutlined /> : <CloseCircleOutlined />} />
          </Card>
        </Col>
      </Row>

      {/* 图表区: 趋势 + 饼图 */}
      <Row gutter={[12, 12]}>
        <Col xs={24} lg={14}>
          <Card title="每日发帖趋势" size="small">
            {(data.daily_trend || []).length > 0
              ? <ReactECharts option={trendOption} style={{ height: 220 }} />
              : <Empty description="暂无趋势数据" />}
          </Card>
        </Col>
        <Col xs={24} lg={10}>
          <Card title="情感分布" size="small">
            {sentimentData.length > 0
              ? <ReactECharts option={pieOption} style={{ height: 220 }} />
              : <Empty description="暂无情感数据" />}
          </Card>
        </Col>
      </Row>

      {/* 词云 + Top10 */}
      <Row gutter={[12, 12]} style={{ marginTop: 12 }}>
        <Col xs={24} lg={12}>
          <Card title="热词云图 (本周)" size="small">
            {wordCloudWords.length > 0 ? (
              <WordCloud
                words={wordCloudWords.map(w => ({ text: w.word, value: w.count }))}
                height={240}
              />
            ) : (
              <Empty description="暂无足够数据" />
            )}
          </Card>
        </Col>
        <Col xs={24} lg={12}>
          <Card title={<><FireOutlined /> 实时热榜 Top10</>} size="small" style={{ maxHeight: 340, overflow: "auto" }}>
            <DashboardHotPosts />
          </Card>
        </Col>
      </Row>
    </div>
  );
}

/** 内嵌热榜组件 — 独立 query 避免阻塞主仪表盘加载 */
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
        <List.Item style={{ padding: "6px 0" }}>
          <Space style={{ width: "100%", justifyContent: "space-between" }}>
            <Space size={4}>
              <Tag color={idx < 3 ? "red" : "default"} style={{ minWidth: 20, textAlign: "center" }}>
                {idx + 1}
              </Tag>
              <Text ellipsis style={{ maxWidth: screens.xs ? 180 : 280 }}>
                {item.name?.slice(0, 50)}
              </Text>
            </Space>
            <Space size={12} style={{ flexShrink: 0 }}>
              <Text type="secondary"><FireOutlined /> {item.hot}</Text>
              <Text type="secondary"><MessageOutlined /> {item.commentsum}</Text>
              <Text type="secondary"><LikeOutlined /> {item.zansum}</Text>
            </Space>
          </Space>
        </List.Item>
      )}
    />
  );
}

export default DashboardPage;
