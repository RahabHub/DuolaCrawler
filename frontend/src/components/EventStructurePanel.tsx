/**
 * 事件实体、来源与扩散路径面板。
 * Author: Rahab
 */

import { Card, Col, Empty, Progress, Row, Space, Tag, Timeline, Typography } from "antd";
import { Link } from "react-router-dom";
import dayjs from "dayjs";

import type { EventBriefing } from "../api/client";

const { Text } = Typography;

interface EventStructurePanelProps {
  entities: EventBriefing["entities"];
  sources: EventBriefing["source_distribution"];
  path: EventBriefing["propagation_path"];
}

const phaseLabel = {
  origin: "源头",
  amplification: "扩散",
  escalation: "升温",
};

export default function EventStructurePanel({
  entities,
  sources,
  path,
}: EventStructurePanelProps) {
  const maxInteraction = Math.max(...sources.map((item) => item.interaction), 1);
  return (
    <Card title="传播结构研判">
      <Row gutter={[24, 20]}>
        <Col xs={24} lg={7}>
          <Text strong>涉及主体</Text>
          <div style={{ marginTop: 12 }}>
            {entities.length ? (
              <Space wrap>
                {entities.map((entity) => (
                  <Tag color="cyan" key={entity.name}>
                    {entity.name} · {entity.mentions} 次
                  </Tag>
                ))}
              </Space>
            ) : <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂未识别明确主体" />}
          </div>
        </Col>
        <Col xs={24} md={12} lg={8}>
          <Text strong>讨论来源</Text>
          <Space direction="vertical" size={10} style={{ width: "100%", marginTop: 12 }}>
            {sources.slice(0, 5).map((source) => (
              <div key={source.source}>
                <Space style={{ width: "100%", justifyContent: "space-between" }}>
                  <Text>{source.source}</Text>
                  <Text type="secondary">{source.post_count} 条</Text>
                </Space>
                <Progress
                  percent={Math.round(source.interaction / maxInteraction * 100)}
                  showInfo={false}
                  strokeColor="var(--color-primary)"
                  size="small"
                />
              </div>
            ))}
          </Space>
        </Col>
        <Col xs={24} md={12} lg={9}>
          <Text strong>扩散路径</Text>
          <Timeline
            style={{ marginTop: 16 }}
            items={path.slice(-6).map((node) => ({
              color: node.phase === "escalation" ? "red" : "#087e8b",
              children: (
                <div>
                  <Space wrap size={6}>
                    <Tag color={node.phase === "escalation" ? "volcano" : "default"}>
                      {phaseLabel[node.phase]}
                    </Tag>
                    <Text type="secondary">
                      {dayjs(node.occurred_at).format("MM-DD HH:mm")}
                    </Text>
                  </Space>
                  <div><Link to={`/posts/${node.post_id}`}>{node.source} · 原帖 #{node.post_id}</Link></div>
                </div>
              ),
            }))}
          />
        </Col>
      </Row>
    </Card>
  );
}
