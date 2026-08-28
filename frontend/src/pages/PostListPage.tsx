/**
 * 帖子浏览页 — 按时间线展示帖子，支持搜索和筛选。
 * Author: Rahab
 */

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  Card, Input, Select, Tag, Space, List, Typography, Skeleton, Empty, Badge, Grid,
} from "antd";
import {
  SearchOutlined, FireOutlined, MessageOutlined,
  LikeOutlined, ShareAltOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import { fetchPosts } from "../api/client";
import type { PostItem } from "../api/client";

const { Text, Paragraph } = Typography;

const sentimentColors: Record<string, string> = {
  positive: "#16a34a", negative: "#e74c3c", neutral: "#64748b", urgent: "#dc2626", unknown: "default",
};
const riskColors: Record<string, string> = {
  critical: "#dc2626", high: "#ea580c", medium: "#ca8a04", low: "#2563eb", none: "default",
};

function PostListPage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const screens = Grid.useBreakpoint();
  const searchKeyword = searchParams.get("keyword") || "";
  const sentiment = searchParams.get("sentiment") || "";
  const riskLevel = searchParams.get("risk_level") || "";
  const xinkeOnly = searchParams.get("xinke_only") === "true";
  const pageValue = Number(searchParams.get("page") || "1");
  const page = Number.isInteger(pageValue) && pageValue > 0 ? pageValue : 1;
  const [keyword, setKeyword] = useState(searchKeyword);

  useEffect(() => {
    setKeyword(searchKeyword);
  }, [searchKeyword]);

  const updateListState = (
    updates: Record<string, string | number | boolean>,
  ) => {
    const nextParams = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      const isDefaultPage = key === "page" && value === 1;
      if (value === "" || value === false || isDefaultPage) {
        nextParams.delete(key);
      } else {
        nextParams.set(key, String(value));
      }
    }
    setSearchParams(nextParams, { replace: true });
  };

  const { data, isLoading } = useQuery({
    queryKey: ["posts", page, searchKeyword, sentiment, riskLevel, xinkeOnly],
    queryFn: () => fetchPosts({
      page, page_size: 20, keyword: searchKeyword,
      sentiment, risk_level: riskLevel,
      xinke_only: xinkeOnly, sort_by: "createtime",
    }),
  });

  return (
    <div>
      <Typography.Title level={3}>帖子浏览</Typography.Title>

      {/* 搜索栏 */}
      <div style={{ marginBottom: 16, padding: 16, background: "var(--color-surface)", borderRadius: "var(--radius-md)", border: "1px solid var(--color-border)" }}>
        <Space wrap size={[8, 8]} style={{ width: "100%" }}>
        <Input.Search
          placeholder="搜索帖子..."
          value={keyword}
          onChange={(e) => setKeyword(e.target.value)}
          onSearch={(v) => updateListState({ keyword: v, page: 1 })}
          style={{ width: screens.xs ? "100%" : 280 }}
          prefix={<SearchOutlined />}
          allowClear
          size="middle"
        />
        <Select
          placeholder="情感筛选"
          value={sentiment || undefined}
          onChange={(v) => updateListState({ sentiment: v || "", page: 1 })}
          allowClear
          style={{ width: 120 }}
          options={[
            { label: "正面", value: "positive" },
            { label: "负面", value: "negative" },
            { label: "中性", value: "neutral" },
            { label: "紧急", value: "urgent" },
          ]}
        />
        <Select
          placeholder="风险等级"
          value={riskLevel || undefined}
          onChange={(v) => updateListState({ risk_level: v || "", page: 1 })}
          allowClear
          style={{ width: 120 }}
          options={[
            { label: "严重", value: "critical" },
            { label: "高", value: "high" },
            { label: "中", value: "medium" },
            { label: "低", value: "low" },
          ]}
        />
        <Tag.CheckableTag
          checked={xinkeOnly}
          onChange={(v) => updateListState({ xinke_only: v, page: 1 })}
          style={{ padding: "4px 12px", border: "1px solid #d9d9d9" }}
        >
          仅信科院
        </Tag.CheckableTag>
      </Space>
      </div>

      {/* 帖子列表 */}
      {isLoading ? (
        <Skeleton active paragraph={{ rows: 5 }} />
      ) : data && data.items.length > 0 ? (
        <List
          dataSource={data.items}
          pagination={{
            current: page, total: data.total, pageSize: 20,
            onChange: (p) => updateListState({ page: p }),
          }}
          renderItem={(post: PostItem) => (
            <Card
              className="post-card"
              style={{ marginBottom: 12 }}
              onClick={() => navigate(`/posts/${post.id}`)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                <div style={{ flex: 1 }}>
                  <Paragraph
                    ellipsis={{ rows: 3 }}
                    className="post-content"
                    style={{ marginBottom: 8 }}
                  >
                    {post.name}
                  </Paragraph>
                  <Space size="small" wrap>
                    <Text type="secondary">{post.nickname}</Text>
                    {post.topic_name && <Tag>{post.topic_name}</Tag>}
                    <Text type="secondary">{dayjs(post.createtime).format("MM-DD HH:mm")}</Text>
                    {post.sentiment_label !== "unknown" && (
                      <Tag color={sentimentColors[post.sentiment_label]}>{post.sentiment_label}</Tag>
                    )}
                    {post.risk_level !== "none" && (
                      <Tag color={riskColors[post.risk_level]}>{post.risk_level}</Tag>
                    )}
                    {post.is_xinke_relevant && <Tag color="purple">信科</Tag>}
                  </Space>
                </div>
                <Space style={{ minWidth: 160, justifyContent: "flex-end" }}>
                  <Badge count={post.hot} overflowCount={9999} color="orange">
                    <FireOutlined style={{ fontSize: 16 }} />
                  </Badge>
                  <Badge count={post.commentsum} overflowCount={999}>
                    <MessageOutlined style={{ fontSize: 16 }} />
                  </Badge>
                  <Badge count={post.zansum} overflowCount={999}>
                    <LikeOutlined style={{ fontSize: 16 }} />
                  </Badge>
                  <Text type="secondary"><ShareAltOutlined /> {post.sharenum}</Text>
                </Space>
              </div>
            </Card>
          )}
        />
      ) : (
        <Empty description="暂无帖子数据" />
      )}
    </div>
  );
}

export default PostListPage;
