/**
 * 帖子详情页 — 完整内容、评论、AI 分析结果、关联图片。
 * Author: Rahab
 */

import { useParams, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Card, Typography, Tag, Space, Spin, Divider, List, Image, Empty, Button, Descriptions,
} from "antd";
import { ArrowLeftOutlined, FireOutlined, MessageOutlined, LikeOutlined } from "@ant-design/icons";
import dayjs from "dayjs";
import { fetchPostDetail } from "../api/client";

const { Text, Paragraph, Title } = Typography;

const sentimentColors: Record<string, string> = {
  positive: "#16a34a", negative: "#e74c3c", neutral: "#64748b", urgent: "#dc2626", unknown: "default",
};

function PostDetailPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();

  const { data: post, isLoading } = useQuery({
    queryKey: ["post", id],
    queryFn: () => fetchPostDetail(Number(id)),
    enabled: !!id,
  });

  if (isLoading) return <Spin size="large" style={{ display: "block", margin: "100px auto" }} />;
  if (!post) return <Empty description="帖子不存在" />;

  return (
    <div style={{ maxWidth: 800, margin: "0 auto" }}>
      <Button icon={<ArrowLeftOutlined />} onClick={() => navigate(-1)} style={{ marginBottom: 16 }}>
        返回
      </Button>

      <Card>
        {/* 标题与元信息 */}
        <Space style={{ marginBottom: 12 }} wrap>
          {post.topic_name && <Tag color="blue">{post.topic_name}</Tag>}
          {post.is_xinke_relevant && <Tag color="purple">信科院</Tag>}
          {post.sentiment_label !== "unknown" && (
            <Tag color={sentimentColors[post.sentiment_label]}>{post.sentiment_label}</Tag>
          )}
          {post.risk_level !== "none" && (
            <Tag color="volcano">{post.risk_level}</Tag>
          )}
        </Space>

        <Paragraph className="post-content" style={{ fontSize: 15, lineHeight: 1.8 }}>
          {post.name}
        </Paragraph>

        <Descriptions size="small" column={4} style={{ marginTop: 16 }}>
          <Descriptions.Item label="发帖人">{post.nickname}</Descriptions.Item>
          <Descriptions.Item label="时间">{dayjs(post.createtime).format("YYYY-MM-DD HH:mm")}</Descriptions.Item>
          <Descriptions.Item label={<><FireOutlined /> 热度</>}>{post.hot}</Descriptions.Item>
          <Descriptions.Item label={<><MessageOutlined /> 评论</>}>{post.commentsum}</Descriptions.Item>
          <Descriptions.Item label={<><LikeOutlined /> 点赞</>}>{post.zansum}</Descriptions.Item>
          <Descriptions.Item label="分享">{post.sharenum}</Descriptions.Item>
        </Descriptions>

        {/* AI 分析卡片 */}
        <Card
          size="small"
          title="AI 分析"
          style={{ marginTop: 16, background: "#fafafa" }}
        >
          {post.sentiment_label !== "unknown" || post.risk_level !== "none" ? (
            <Descriptions size="small" column={2}>
              <Descriptions.Item label="情感倾向">
                <Tag color={(sentimentColors as any)[post.sentiment_label] || "default"}>
                  {post.sentiment_label}
                </Tag>
                {post.sentiment_score && (
                  <Text type="secondary" style={{ marginLeft: 4, fontSize: 12 }}>
                    置信度 {(post.sentiment_score * 100).toFixed(0)}%
                  </Text>
                )}
              </Descriptions.Item>
              <Descriptions.Item label="风险等级">
                {post.risk_level !== "none" ? (
                  <Tag color="volcano">{post.risk_level}</Tag>
                ) : (
                  <Tag color="green">无风险</Tag>
                )}
              </Descriptions.Item>
              {post.risk_categories && post.risk_categories.length > 0 && !post.risk_categories.includes("normal") && (
                <Descriptions.Item label="风险类别" span={2}>
                  <Space wrap>
                    {post.risk_categories.map((c: string) => (
                      <Tag key={c} color="orange">{c}</Tag>
                    ))}
                  </Space>
                </Descriptions.Item>
              )}
              {post.risk_summary && (
                <Descriptions.Item label="风险说明" span={2}>
                  <Text type="warning">{post.risk_summary}</Text>
                </Descriptions.Item>
              )}
            </Descriptions>
          ) : (
            <Text type="secondary">暂未完成 AI 分析</Text>
          )}
        </Card>
      </Card>

      {/* 图片 */}
      {(post.local_images?.length > 0 || post.images?.length > 0) && (
        <Card title="图片" style={{ marginTop: 16 }}>
          <Image.PreviewGroup>
            <Space wrap>
              {(post.local_images || post.images || []).map((url: string, i: number) => {
                const src = url.startsWith("static/")
                  ? `http://localhost:8000/${url}`
                  : url;
                return <Image key={i} src={src} width={200} style={{ objectFit: "cover" }} />;
              })}
            </Space>
          </Image.PreviewGroup>
        </Card>
      )}

      {/* 评论 */}
      <Card title={`评论 (${post.comments?.length || 0})`} style={{ marginTop: 16 }}>
        {post.comments?.length > 0 ? (
          <List
            dataSource={post.comments}
            renderItem={(c: any) => (
              <List.Item>
                <List.Item.Meta
                  title={<Space>{c.username} <Text type="secondary">{dayjs(c.createtime).format("MM-DD HH:mm")}</Text></Space>}
                  description={c.name}
                />
              </List.Item>
            )}
          />
        ) : (
          <Empty description="暂无评论" />
        )}
      </Card>
    </div>
  );
}

export default PostDetailPage;
