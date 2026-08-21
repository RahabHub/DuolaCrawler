/**
 * 事件详情 — 信号轨迹、关键节点与原始证据。
 * Author: Rahab
 */

import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { Alert, Button, Card, Col, Empty, Row, Skeleton, Space, Statistic, Tag, Timeline, Typography } from "antd";
import { ArrowLeftOutlined, FileSearchOutlined } from "@ant-design/icons";
import LineChart from "../components/LineChart";
import dayjs from "dayjs";

import { fetchEventBriefing, fetchEventDetail } from "../api/client";
import EventStructurePanel from "../components/EventStructurePanel";

const { Paragraph, Text, Title } = Typography;

export default function EventDetailPage() {
  const eventId = Number(useParams<{ id: string }>().id);
  const query = useQuery({
    queryKey: ["event-detail", eventId],
    queryFn: () => fetchEventDetail(eventId),
    enabled: Number.isFinite(eventId),
  });
  const briefing = useQuery({
    queryKey: ["event-briefing", eventId],
    queryFn: () => fetchEventBriefing(eventId),
    enabled: Number.isFinite(eventId),
  });

  if (query.isLoading) return <Skeleton active paragraph={{ rows: 14 }} />;
  if (query.isError || !query.data) {
    return <Alert type="error" showIcon message="事件详情加载失败"
      action={<Button onClick={() => query.refetch()}>重试</Button>} />;
  }
  const event = query.data;
  const option = {
    animationDuration: 500,
    tooltip: { trigger: "axis" },
    legend: { data: ["热度", "评论", "风险"], bottom: 0 },
    grid: { left: 44, right: 24, top: 28, bottom: 52 },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: event.metrics.map((item) => dayjs(item.snapshot_at).format("MM-DD HH:mm")),
      axisLabel: { color: "#718096" },
    },
    yAxis: [
      { type: "value", axisLabel: { color: "#718096" }, splitLine: { lineStyle: { color: "#e7edf2" } } },
      { type: "value", min: 0, max: 1, show: false },
    ],
    series: [
      { name: "热度", type: "line", smooth: 0.35, symbol: "circle", data: event.metrics.map((item) => item.heat_score), lineStyle: { width: 3, color: "#087e8b" }, itemStyle: { color: "#087e8b" }, areaStyle: { color: "rgba(8,126,139,.10)" } },
      { name: "评论", type: "line", smooth: true, data: event.metrics.map((item) => item.comment_count), lineStyle: { color: "#2f5d8a" }, itemStyle: { color: "#2f5d8a" } },
      { name: "风险", type: "line", yAxisIndex: 1, step: "end", data: event.metrics.map((item) => item.risk_score), lineStyle: { color: "#d94835", type: "dashed" }, itemStyle: { color: "#d94835" } },
    ],
  };

  return (
    <section className="workspace-page">
      <Link to="/events"><ArrowLeftOutlined /> 返回事件中心</Link>
      <header className="event-hero">
        <div>
          <Text className="page-eyebrow">SIGNAL TRACE · #{event.id}</Text>
          <Title level={2}>{event.title}</Title>
          <Paragraph>{event.summary || "事件摘要尚在生成"}</Paragraph>
        </div>
        <Space wrap><Tag color="red">{event.risk_level}</Tag><Tag color="cyan">学院关联 {Math.round(event.college_relevance * 100)}%</Tag></Space>
      </header>

      <Row gutter={[12, 12]}>
        <Col xs={12} md={6}><Card><Statistic title="当前热度" value={event.heat_score} precision={1} /></Card></Col>
        <Col xs={12} md={6}><Card><Statistic title="突发倍数" value={event.burst_score} precision={1} suffix="×" /></Card></Col>
        <Col xs={12} md={6}><Card><Statistic title="争议度" value={event.controversy_score * 100} precision={0} suffix="%" /></Card></Col>
        <Col xs={12} md={6}><Card><Statistic title="独立参与者" value={event.participant_count} /></Card></Col>
      </Row>

      {briefing.data && (
        <Card
          title="研判结论"
          extra={(
            <Space>
              <Tag color={briefing.data.stage === "escalating" ? "volcano" : "blue"}>{briefing.data.stage_label}</Tag>
              <Link to={`/agent?event_id=${event.id}`}><Button type="primary">向 AI 追问</Button></Link>
            </Space>
          )}
        >
          <Paragraph style={{ fontSize: 16 }}>{briefing.data.conclusion}</Paragraph>
          <Row gutter={[12, 12]}>
            {briefing.data.key_findings.map((finding) => (
              <Col xs={24} md={8} key={finding.label}>
                <Statistic title={finding.label} value={finding.value} />
                <Text type="secondary">{finding.basis}</Text>
              </Col>
            ))}
          </Row>
          <Space wrap style={{ marginTop: 16 }}>
            <Text type="secondary">主要依据：</Text>
            {briefing.data.citations.slice(0, 5).map((citation) => (
              <Link to={citation.url} key={citation.post_id}>
                原帖 #{citation.post_id}
              </Link>
            ))}
          </Space>
          {briefing.data.key_turning_points.length > 0 && (
            <Text type="secondary" style={{ display: "block", marginTop: 10 }}>
              已识别 {briefing.data.key_turning_points.length} 个关键转折，均可回溯至时间线证据。
            </Text>
          )}
        </Card>
      )}

      {briefing.data && (
        <EventStructurePanel
          entities={briefing.data.entities}
          sources={briefing.data.source_distribution}
          path={briefing.data.propagation_path}
        />
      )}

      <Card className="signal-chart" title="事件信号轨迹">
        {event.metrics.length ? <LineChart option={option} style={{ height: 360 }} /> : <Empty description="等待下一次指标快照" />}
      </Card>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={9}>
          <Card title="关键时间线" className="timeline-panel">
            {event.timeline.length ? <Timeline items={event.timeline.map((node) => ({
              color: node.node_type === "risk_escalation" ? "red" : "#087e8b",
              children: <div><Text type="secondary">{dayjs(node.occurred_at).format("YYYY-MM-DD HH:mm")}</Text><Title level={5}>{node.title}</Title><Paragraph>{node.summary}</Paragraph></div>,
            }))} /> : <Empty description="暂无关键节点" />}
          </Card>
        </Col>
        <Col xs={24} lg={15}>
          <Card title={`证据内容 · ${event.members.length} 条`}>
            <div className="evidence-list">
              {event.members.map((member) => (
                <article className="evidence-item" key={member.post_id}>
                  <Space wrap><Tag>{dayjs(member.createtime).format("MM-DD HH:mm")}</Tag><Tag color="blue">关联 {Math.round(member.similarity * 100)}%</Tag><Text type="secondary">{member.reason}</Text></Space>
                  <Paragraph ellipsis={{ rows: 3 }}>{member.content}</Paragraph>
                  <Link to={`/posts/${member.post_id}`}><FileSearchOutlined /> 打开原帖证据</Link>
                </article>
              ))}
            </div>
          </Card>
        </Col>
      </Row>
    </section>
  );
}
