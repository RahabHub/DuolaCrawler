/**
 * 高级搜索页 — 关键词搜索 + AI 语义搜索 + 结果展示。
 * Author: Rahab
 */

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Card, Input, Button, Select, Tag, Space, Typography, List, Segmented,
  Skeleton, Empty, Badge, Grid, Divider, Alert,
} from "antd";
import {
  SearchOutlined, RobotOutlined, FireOutlined, MessageOutlined,
  LikeOutlined, BulbOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import { advancedSearch, aiSearch } from "../api/client";

const { Text, Title, Paragraph } = Typography;
const { useBreakpoint } = Grid;

const sentimentColors: Record<string, string> = {
  positive: "#16a34a", negative: "#e74c3c", neutral: "#64748b", urgent: "#dc2626", unknown: "default",
};

function SearchPage() {
  const screens = useBreakpoint();
  const [mode, setMode] = useState<string>("keyword");
  const [query, setQuery] = useState("");
  const [aiQuery, setAiQuery] = useState("");
  const [period, setPeriod] = useState<string>("");
  const [sentiment, setSentiment] = useState<string>("");
  const [riskLevel, setRiskLevel] = useState<string>("");
  const [source, setSource] = useState<string>("posts");
  const [xinkeOnly, setXinkeOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [submittedQuery, setSubmittedQuery] = useState<Record<string, any>>({});
  const [searchType, setSearchType] = useState<"advanced" | "ai">("advanced");

  const { data, isLoading } = useQuery({
    queryKey: ["search", submittedQuery],
    queryFn: () => {
      if (!submittedQuery.type) return null;
      if (submittedQuery.type === "ai") {
        return aiSearch(submittedQuery.query, submittedQuery.page);
      }
      return advancedSearch(submittedQuery.params);
    },
    enabled: !!submittedQuery.type,
  });

  const handleKeywordSearch = () => {
    setSearchType("advanced");
    setSubmittedQuery({
      type: "advanced",
      params: { query, period, sentiment, risk_level: riskLevel, source, xinke_only: xinkeOnly, page },
      page,
    });
  };

  const handleAiSearch = () => {
    setSearchType("ai");
    setSubmittedQuery({ type: "ai", query: aiQuery, page });
  };

  const examples = [
    { label: "宿舍热水", query: "宿舍 + 热水", type: "keyword" },
    { label: "辅导员投诉", query: "辅导员 投诉 period:week sentiment:negative", type: "keyword" },
    { label: "AI: 信科院教学问题", query: "帮我找最近关于信科院教学问题的帖子", type: "ai" },
  ];

  return (
    <div>
      <Title level={screens.xs ? 4 : 3}>
        <SearchOutlined /> 高级搜索
      </Title>

      {/* 搜索模式 */}
      <Segmented
        value={mode}
        onChange={(v) => setMode(v as string)}
        options={[
          { label: "关键词搜索", value: "keyword" },
          { label: <><RobotOutlined /> AI 搜索</>, value: "ai" },
        ]}
        style={{ marginBottom: 16 }}
      />

      {/* 关键词搜索 */}
      {mode === "keyword" && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Space direction="vertical" style={{ width: "100%" }} size="middle">
            <Input.Search
              size="large"
              placeholder='例如: 宿舍 + 热水  (AND),  辅导员 投诉  (OR)'
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onSearch={handleKeywordSearch}
              enterButton="搜索"
            />
            <Space wrap>
              <Select
                placeholder="时间范围" value={period || undefined}
                onChange={(v) => setPeriod(v || "")} allowClear style={{ width: 120 }}
                options={[
                  { label: "今天", value: "today" }, { label: "本周", value: "week" },
                  { label: "本月", value: "month" },
                ]}
              />
              <Select
                placeholder="情感" value={sentiment || undefined}
                onChange={(v) => setSentiment(v || "")} allowClear style={{ width: 100 }}
                options={[
                  { label: "正面", value: "positive" }, { label: "负面", value: "negative" },
                  { label: "中性", value: "neutral" },
                ]}
              />
              <Select
                placeholder="风险" value={riskLevel || undefined}
                onChange={(v) => setRiskLevel(v || "")} allowClear style={{ width: 100 }}
                options={[
                  { label: "严重", value: "critical" }, { label: "高", value: "high" },
                  { label: "中", value: "medium" }, { label: "低", value: "low" },
                ]}
              />
              <Select
                value={source} onChange={(v) => setSource(v)} style={{ width: 100 }}
                options={[
                  { label: "帖子", value: "posts" }, { label: "评论", value: "comments" },
                  { label: "全部", value: "all" },
                ]}
              />
              <Tag.CheckableTag checked={xinkeOnly} onChange={setXinkeOnly}
                style={{ padding: "4px 12px", border: "1px solid #d9d9d9" }}>
                仅信科院
              </Tag.CheckableTag>
            </Space>
            <Space size={4} wrap>
              <BulbOutlined />
              <Text type="secondary" style={{ fontSize: 12 }}>试试: </Text>
              {examples.filter(e => e.type === "keyword").map(e => (
                <Tag key={e.label} color="blue" style={{ cursor: "pointer" }}
                  onClick={() => setQuery(e.query)}>{e.label}</Tag>
              ))}
            </Space>
          </Space>
        </Card>
      )}

      {/* AI 搜索 */}
      {mode === "ai" && (
        <Card size="small" style={{ marginBottom: 16 }}>
          <Space direction="vertical" style={{ width: "100%" }} size="middle">
            <Input.Search
              size="large"
              placeholder="用自然语言描述你想找的帖子，例如: 帮我找最近关于信科院教学问题的帖子"
              value={aiQuery}
              onChange={(e) => setAiQuery(e.target.value)}
              onSearch={handleAiSearch}
              enterButton={<><RobotOutlined /> AI 搜索</>}
            />
            <Space size={4} wrap>
              <BulbOutlined />
              {examples.filter(e => e.type === "ai").map(e => (
                <Tag key={e.label} color="purple" style={{ cursor: "pointer" }}
                  onClick={() => setAiQuery(e.query)}>{e.label}</Tag>
              ))}
            </Space>
          </Space>
        </Card>
      )}

      {/* AI 解析结果 */}
      {data?.parsed_filters && (
        <Alert
          type="info"
          message={
            <Space wrap>
              <Text>{data.ai_summary}</Text>
              {data.parsed_filters.keywords && <Tag>关键词: {data.parsed_filters.keywords}</Tag>}
              {data.parsed_filters.period && <Tag>时间: {data.parsed_filters.period}</Tag>}
              {data.parsed_filters.sentiment && <Tag>情感: {data.parsed_filters.sentiment}</Tag>}
              {data.parsed_filters.risk_level && <Tag>风险: {data.parsed_filters.risk_level}</Tag>}
            </Space>
          }
          style={{ marginBottom: 16 }}
          closable
        />
      )}

      {/* 搜索结果 */}
      {isLoading ? (
        <Skeleton active paragraph={{ rows: 5 }} />
      ) : data?.items ? (
        <div>
          <Text type="secondary" style={{ marginBottom: 12, display: "block" }}>
            共找到 {data.total} 条结果
            {data.all_terms?.length > 0 && `，搜索词: ${data.all_terms.join(", ")}`}
          </Text>

          {/* 评论命中 */}
          {data.comment_hits?.length > 0 && (
            <Card size="small" title={`评论命中 (${data.comment_hits.length})`} style={{ marginBottom: 12 }}>
              {data.comment_hits.slice(0, 5).map((c: any) => (
                <div key={c.comment_id} style={{ marginBottom: 8, padding: "8px 12px", background: "#fafafa", borderRadius: 6 }}>
                  <Space>
                    <Tag color="orange">评论</Tag>
                    <Text>{c.content?.slice(0, 100)}</Text>
                    <Text type="secondary">— {c.username}</Text>
                  </Space>
                </div>
              ))}
            </Card>
          )}

          {/* 帖子列表 */}
          <List
            dataSource={data.items}
            pagination={{ current: page, total: data.total, pageSize: 20, onChange: (p) => setPage(p) }}
            renderItem={(post: any) => (
              <Card className="post-card" style={{ marginBottom: 12 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start" }}>
                  <div style={{ flex: 1 }}>
                    <Paragraph ellipsis={{ rows: 3 }} className="post-content" style={{ marginBottom: 8 }}>
                      {post.name}
                    </Paragraph>

                    {/* 匹配原因 */}
                    {post.match_reasons?.length > 0 && (
                      <div style={{ marginBottom: 8 }}>
                        {post.match_reasons.map((r: string, i: number) => (
                          <Tag key={i} color="orange" style={{ marginBottom: 4 }}>{r}</Tag>
                        ))}
                      </div>
                    )}

                    {/* 高亮片段 */}
                    {post.highlights?.length > 0 && (
                      <div style={{ marginBottom: 8, padding: 8, background: "#fffbe6", borderRadius: 4 }}>
                        {post.highlights.map((h: string, i: number) => (
                          <Text key={i} style={{ fontSize: 12, display: "block", marginBottom: 2 }}>
                            "...{h}..."
                          </Text>
                        ))}
                      </div>
                    )}

                    <Space size="small" wrap>
                      <Text type="secondary">{post.nickname}</Text>
                      {post.topic_name && <Tag>{post.topic_name}</Tag>}
                      <Text type="secondary">{dayjs(post.createtime).format("MM-DD HH:mm")}</Text>
                      {post.sentiment_label !== "unknown" && (
                        <Tag color={sentimentColors[post.sentiment_label]}>{post.sentiment_label}</Tag>
                      )}
                      {post.risk_level !== "none" && (
                        <Tag color="volcano">{post.risk_level}</Tag>
                      )}
                      {post.is_xinke_relevant && <Tag color="purple">信科</Tag>}
                    </Space>
                  </div>
                  <Space style={{ minWidth: 120, justifyContent: "flex-end" }}>
                    <Badge count={post.hot} overflowCount={9999} color="orange"><FireOutlined /></Badge>
                    <Badge count={post.commentsum} overflowCount={999}><MessageOutlined /></Badge>
                    <Badge count={post.zansum} overflowCount={999}><LikeOutlined /></Badge>
                  </Space>
                </div>
              </Card>
            )}
          />
        </div>
      ) : submittedQuery.type ? (
        <Empty description="未找到匹配结果" />
      ) : null}
    </div>
  );
}

export default SearchPage;
