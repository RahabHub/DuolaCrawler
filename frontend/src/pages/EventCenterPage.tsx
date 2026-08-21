/**
 * 事件中心 — 事件级筛选、升温识别与处置入口。
 * Author: Rahab
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Empty,
  Pagination,
  Progress,
  Segmented,
  Skeleton,
  Space,
  Tag,
  Typography,
} from "antd";
import {
  ArrowRightOutlined,
  FireOutlined,
  RadarChartOutlined,
  TeamOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";

import { fetchEvents } from "../api/client";
import type { EventItem } from "../api/client";

const { Paragraph, Text, Title } = Typography;
const riskLabels: Record<string, string> = {
  critical: "严重",
  high: "高风险",
  medium: "关注",
  low: "低风险",
  none: "常规",
};
const riskColors: Record<string, string> = {
  critical: "red",
  high: "volcano",
  medium: "gold",
  low: "blue",
  none: "default",
};

function EventCard({ event }: { event: EventItem }) {
  const navigate = useNavigate();
  return (
    <Card className="event-row" onClick={() => navigate(`/events/${event.id}`)}>
      <div className="event-row__signal" data-risk={event.risk_level} />
      <div className="event-row__body">
        <Space wrap size={6}>
          <Tag color={riskColors[event.risk_level]}>{riskLabels[event.risk_level]}</Tag>
          {event.college_relevance >= 0.5 && <Tag color="cyan">信科院重点</Tag>}
          {event.burst_score >= 2 && <Tag icon={<FireOutlined />} color="orange">正在升温</Tag>}
        </Space>
        <Title level={4}>{event.title}</Title>
        <Paragraph ellipsis={{ rows: 2 }}>{event.summary || "尚未生成事件摘要"}</Paragraph>
        <div className="event-row__meta">
          <Space size="large" wrap>
            <Text type="secondary"><TeamOutlined /> {event.participant_count} 人参与</Text>
            <Text type="secondary">热度 {event.heat_score.toFixed(1)}</Text>
            <Text type="secondary">最近更新 {dayjs(event.last_activity_at).format("MM-DD HH:mm")}</Text>
          </Space>
          <Button type="text" icon={<ArrowRightOutlined />} aria-label={`查看事件 ${event.title}`} />
        </div>
        <div className="event-row__measures">
          <span>争议度</span>
          <Progress percent={Math.round(event.controversy_score * 100)} showInfo={false} size="small" />
          <span>学院关联</span>
          <Progress percent={Math.round(event.college_relevance * 100)} showInfo={false} size="small" strokeColor="#087e8b" />
        </div>
      </div>
    </Card>
  );
}

export default function EventCenterPage() {
  const [scope, setScope] = useState<"college" | "school">("college");
  const [page, setPage] = useState(1);
  const query = useQuery({
    queryKey: ["events", scope, page],
    queryFn: () => fetchEvents({ page, page_size: 12, college_only: scope === "college" }),
  });

  return (
    <section className="workspace-page" aria-labelledby="event-center-title">
      <header className="page-heading">
        <div>
          <Text className="page-eyebrow">EVENT INTELLIGENCE · 事件研判</Text>
          <Title id="event-center-title" level={2}>事件中心</Title>
          <Paragraph>把同一议题的帖子、评论增量和风险变化归到一条演进轨迹中。</Paragraph>
        </div>
        <Segmented
          value={scope}
          onChange={(value) => { setScope(value as "college" | "school"); setPage(1); }}
          options={[
            { label: "信科院重点", value: "college" },
            { label: "全校观察", value: "school" },
          ]}
        />
      </header>

      {query.isError && (
        <Alert type="error" showIcon message="事件数据加载失败" description="检查后端服务后重试。"
          action={<Button onClick={() => query.refetch()}>重试</Button>} />
      )}
      {query.isLoading ? (
        <Skeleton active paragraph={{ rows: 10 }} />
      ) : query.data?.items.length ? (
        <>
          <div className="event-list">
            {query.data.items.map((event) => <EventCard event={event} key={event.id} />)}
          </div>
          <Pagination current={page} total={query.data.total} pageSize={12}
            showSizeChanger={false} onChange={setPage} />
        </>
      ) : !query.isError ? (
        <Empty image={<RadarChartOutlined className="empty-signal-icon" />}
          description="当前范围内还没有形成事件。完成采集和分析后，系统会自动归并。" />
      ) : null}
    </section>
  );
}
