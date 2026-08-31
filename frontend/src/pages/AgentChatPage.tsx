/**
 * AI Agent 对话页面 — 会话历史 + 记忆持久化。
 * Author: Rahab
 */

import { useState, useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Input, Button, Typography, Card, Space, Spin, Tag, Grid, List, Popconfirm } from "antd";
import {
  SendOutlined, RobotOutlined, UserOutlined, BulbOutlined, ClearOutlined,
  PlusOutlined, MessageOutlined, DeleteOutlined,
} from "@ant-design/icons";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Link, useSearchParams } from "react-router-dom";
import {
  fetchAgentChat, fetchAgentSuggestions, fetchConversations, request,
  type EventCitation,
} from "../api/client";

const { Text, Title } = Typography;
const { useBreakpoint } = Grid;

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  citations?: EventCitation[];
}

function AgentChatPage() {
  const [searchParams] = useSearchParams();
  const parsedEventId = Number(searchParams.get("event_id"));
  const contextEventId = Number.isInteger(parsedEventId) && parsedEventId > 0
    ? parsedEventId
    : undefined;
  const [activeConvId, setActiveConvId] = useState<number | undefined>();
  const [messages, setMessages] = useState<ChatMessage[]>([
    { role: "assistant", content: "你好！我是哆啦舆情分析助手。试试问我问题吧 👇" },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const messagesEnd = useRef<HTMLDivElement>(null);
  const screens = useBreakpoint();
  const requestSequence = useRef(0);

  const { data: conversations, refetch: refetchConvs } = useQuery({
    queryKey: ["conversations"],
    queryFn: fetchConversations,
  });

  const { data: suggestions } = useQuery({
    queryKey: ["agent-suggestions"],
    queryFn: fetchAgentSuggestions,
  });

  useEffect(() => {
    messagesEnd.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const [error, setError] = useState<string | null>(null);
  // 监听窗口级运行时错误，向用户提供可恢复提示。
  useEffect(() => {
    const handler = (e: ErrorEvent) => {
      if (e.target === window && e.error) {
        console.error("Agent page error:", e.error);
        setError("页面出现异常，请刷新重试");
      }
    };
    window.addEventListener("error", handler);
    return () => window.removeEventListener("error", handler);
  }, []);

  const newChat = () => {
    requestSequence.current += 1;
    setActiveConvId(undefined);
    setMessages([{ role: "assistant", content: "新对话开始。有什么想问的？" }]);
  };

  if (error) {
    return (
      <div style={{ textAlign: "center", padding: 60 }}>
        <Text type="danger">{error}</Text>
        <br />
        <Button style={{ marginTop: 16 }} onClick={() => { setError(null); newChat(); }}>
          重新开始
        </Button>
      </div>
    );
  }

  const loadConversation = async (convId: number) => {
    const requestId = ++requestSequence.current;
    setActiveConvId(convId);
    try {
      const data = await request<{ messages: ChatMessage[]; title: string }>(
        `/api/v1/agent/conversations/${convId}`
      );
      if (requestId !== requestSequence.current) return;
      if (data.messages.length > 0) {
        setMessages(data.messages);
      } else {
        setMessages([{ role: "assistant", content: "对话内容为空" }]);
      }
    } catch {
      setMessages([{ role: "assistant", content: "加载失败" }]);
    }
  };

  const handleSend = async (msg?: string, retryCount = 0) => {
    const text = (msg || input).trim();
    if (!text || loading) return;

    if (retryCount === 0) {
      setMessages((prev) => [...prev, { role: "user", content: text }]);
    }
    setInput("");
    setLoading(true);
    setError(null);
    const requestId = ++requestSequence.current;

    try {
      const data = await fetchAgentChat(text, activeConvId, contextEventId);
      if (requestId !== requestSequence.current) return;
      setMessages((prev) => [...prev, {
        role: "assistant",
        content: data.reply,
        citations: data.citations,
      }]);
      if (!activeConvId && data.conversation_id) {
        setActiveConvId(data.conversation_id);
        refetchConvs();
      }
      setError(null);
    } catch (e: any) {
      if (retryCount < 2 && e.message?.includes("fetch")) {
        // 网络错误自动重试
        setMessages((prev) => [...prev, { role: "assistant", content: `请求失败，正在重试 (${retryCount + 1}/2)...` }]);
        setTimeout(() => handleSend(text, retryCount + 1), 2000);
        return;
      }
      const errMsg = e.message?.includes("fetch") || e.message?.includes("Network")
        ? "网络连接失败，请确认后端服务已启动"
        : e.message?.includes("401")
          ? "认证已过期，请重新登录"
          : "分析出错，请稍后重试";
      setMessages((prev) => [...prev, {
        role: "assistant",
        content: `抱歉，${errMsg}。你可以直接重试，当前对话记录不会丢失。`,
      }]);
    } finally {
      setLoading(false);
    }
  };

  const deleteConv = async (convId: number) => {
    await request(`/api/v1/agent/conversations/${convId}`, { method: "DELETE" });
    if (activeConvId === convId) newChat();
    refetchConvs();
  };

  return (
    <div style={{ display: "flex", gap: 12, height: `calc(100vh - ${screens.xs ? 80 : 112}px)` }}>
      {/* 左侧会话列表 */}
      {!screens.xs && (
        <div style={{ width: 220, flexShrink: 0, background: "#fff", borderRadius: 8, padding: 12, overflowY: "auto" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <Text strong>历史对话</Text>
            <Button size="small" icon={<PlusOutlined />} onClick={newChat} />
          </div>
          <List
            size="small"
            dataSource={conversations || []}
            renderItem={(c: any) => (
              <List.Item
                style={{
                  cursor: "pointer", padding: "6px 8px", borderRadius: 6,
                  background: activeConvId === c.id ? "#e6f4ff" : "transparent",
                }}
                onClick={() => loadConversation(c.id)}
                actions={[
                  <Popconfirm title="删除?" onConfirm={(e) => { e?.stopPropagation(); deleteConv(c.id); }}
                    onCancel={(e) => e?.stopPropagation()} key="del">
                    <Button size="small" type="text" danger icon={<DeleteOutlined />}
                      onClick={(e) => e.stopPropagation()} />
                  </Popconfirm>,
                ]}
              >
                <List.Item.Meta
                  avatar={<MessageOutlined />}
                  title={<Text ellipsis style={{ fontSize: 13 }}>{c.title}</Text>}
                />
              </List.Item>
            )}
          />
        </div>
      )}

      {/* 右侧聊天区 */}
      <div style={{ flex: 1, display: "flex", flexDirection: "column" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
          <Space>
            <Title level={screens.xs ? 4 : 3} style={{ margin: 0 }}><RobotOutlined /> AI 助手</Title>
            {contextEventId && <Tag color="cyan">事件 #{contextEventId} 证据模式</Tag>}
          </Space>
          <Space>
            {screens.xs && <Button size="small" icon={<PlusOutlined />} onClick={newChat}>新对话</Button>}
            <Button size="small" icon={<ClearOutlined />} onClick={newChat}>清空</Button>
          </Space>
        </div>

        <div style={{ flex: 1, overflowY: "auto", padding: screens.xs ? 8 : 16, background: "#fff", borderRadius: 8, marginBottom: 8 }}>
          {messages.map((msg, idx) => (
            <div key={idx} style={{
              display: "flex", justifyContent: msg.role === "user" ? "flex-end" : "flex-start",
              padding: screens.xs ? "4px 4px" : "8px 16px",
            }}>
              <div style={{
                maxWidth: screens.xs ? "95%" : "80%",
                background: msg.role === "user" ? "#1677ff" : "#f7f7f7",
                color: msg.role === "user" ? "#fff" : "#333",
                padding: screens.xs ? "8px 12px" : "12px 16px",
                borderRadius: msg.role === "user" ? "12px 12px 0 12px" : "12px 12px 12px 0",
                overflow: "hidden",
              }}>
                <div style={{ marginBottom: 4, opacity: 0.6, fontSize: 12 }}>
                  {msg.role === "user" ? <UserOutlined /> : <RobotOutlined />}
                  {" "}{msg.role === "user" ? "你" : "AI 助手"}
                </div>
                {msg.role === "assistant" ? (
                  <div className="markdown-body" style={{ color: "#333", fontSize: 14, lineHeight: 1.7 }}>
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                    {msg.citations && msg.citations.length > 0 && (
                      <Space wrap size={[8, 6]}>
                        <Text type="secondary">引用证据：</Text>
                        {msg.citations.slice(0, 6).map((citation) => (
                          <Link to={citation.url} key={citation.post_id}>
                            原帖 #{citation.post_id}
                          </Link>
                        ))}
                      </Space>
                    )}
                  </div>
                ) : (
                  <Text style={{ color: "#fff", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{msg.content}</Text>
                )}
              </div>
            </div>
          ))}
          {loading && <div style={{ textAlign: "center", padding: 16 }}><Spin tip="正在检索帖子、评论与事件证据..." /></div>}
          <div ref={messagesEnd} />
        </div>

        {suggestions && messages.length <= 1 && (
          <Card size="small" style={{ marginBottom: 8, background: "#fafafa" }}>
            <Space wrap size={[4, 8]}><BulbOutlined />
              {suggestions.suggestions.map((s: string) => (
                <Tag key={s} color="blue" style={{ cursor: "pointer", padding: "4px 8px", fontSize: 12 }}
                  onClick={() => handleSend(s)}>{s}</Tag>
              ))}
            </Space>
          </Card>
        )}

        <div style={{ display: "flex", gap: 8, background: "#fff", padding: screens.xs ? 8 : 16, borderRadius: 8, alignItems: "flex-end" }}>
          <Input.TextArea value={input} onChange={(e) => setInput(e.target.value)}
            onPressEnter={(e) => { if (!e.shiftKey) { e.preventDefault(); handleSend(); } }}
            placeholder="输入问题，Enter 发送"
            rows={screens.xs ? 1 : 2} disabled={loading} style={{ flex: 1 }} />
          <Button type="primary" icon={<SendOutlined />} onClick={() => handleSend()} loading={loading}>
            {!screens.xs && "发送"}
          </Button>
        </div>
      </div>
    </div>
  );
}

export default AgentChatPage;
