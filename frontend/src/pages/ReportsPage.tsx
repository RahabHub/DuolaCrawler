/**
 * 报告中心 — 周报/月报列表、详情查看、下载、手动生成。
 * Author: Rahab
 */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Typography, Button, Space, Tag, List, Skeleton, Empty, Modal, Descriptions, message, Segmented, Grid,
} from "antd";
import {
  FileTextOutlined, DownloadOutlined, ReloadOutlined,
  MailOutlined, CalendarOutlined, BarChartOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { fetchReports, fetchReportDetail, generateReport } from "../api/client";
import type { ReportItem } from "../api/client";

const { Text, Title, Paragraph } = Typography;
const { useBreakpoint } = Grid;

function ReportsPage() {
  const screens = useBreakpoint();
  const queryClient = useQueryClient();
  const [reportType, setReportType] = useState<string>("weekly");
  const [detailId, setDetailId] = useState<number | null>(null);
  const [generating, setGenerating] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["reports", reportType],
    queryFn: () => fetchReports(reportType),
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["report-detail", detailId],
    queryFn: () => fetchReportDetail(detailId!),
    enabled: !!detailId,
  });

  const handleGenerate = async () => {
    setGenerating(true);
    try {
      const r = await generateReport(reportType);
      message.success(`报告已生成: ${r.title}`);
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch {
      message.error("生成失败，请重试");
    } finally {
      setGenerating(false);
    }
  };

  const handleDownload = (reportId: number, fmt: "docx" | "pdf") => {
    const token = localStorage.getItem("duola_token");
    window.open(
      `http://localhost:8000/api/v1/reports/${reportId}/download/${fmt}`,
      "_blank"
    );
  };

  return (
    <div style={{ maxWidth: 900, margin: "0 auto" }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16, flexWrap: "wrap", gap: 8 }}>
        <Title level={screens.xs ? 4 : 3} style={{ margin: 0 }}>
          <FileTextOutlined /> 报告中心
        </Title>
        <Space>
          <Segmented
            value={reportType}
            onChange={(v) => setReportType(v as string)}
            options={[
              { label: "周报", value: "weekly" },
              { label: "月报", value: "monthly" },
            ]}
          />
          <Button
            type="primary"
            icon={<ReloadOutlined />}
            onClick={handleGenerate}
            loading={generating}
          >
            生成{reportType === "weekly" ? "周报" : "月报"}
          </Button>
        </Space>
      </div>

      <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
        周报每周一 08:00 自动生成，月报每月 1 日 08:00 自动生成。也可随时手动触发生成。
      </Text>

      {isLoading ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : data && data.items.length > 0 ? (
        <List
          dataSource={data.items}
          pagination={{ pageSize: 10, total: data.total }}
          renderItem={(r: ReportItem) => (
            <Card
              hoverable
              style={{ marginBottom: 12 }}
              onClick={() => setDetailId(r.id)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 8 }}>
                <div style={{ flex: 1 }}>
                  <Space>
                    <Tag color={r.report_type === "weekly" ? "blue" : "purple"}>
                      {r.report_type === "weekly" ? "周报" : "月报"}
                    </Tag>
                    {r.email_sent ? <Tag color="green" icon={<MailOutlined />}>已发送</Tag> : null}
                  </Space>
                  <Text strong style={{ display: "block", marginTop: 4 }}>{r.title}</Text>
                  <Text type="secondary">{r.summary?.slice(0, 120)}</Text>
                  <div style={{ marginTop: 4 }}>
                    <Space size="small">
                      <CalendarOutlined />
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        {r.period_start?.slice(0, 10)} ~ {r.period_end?.slice(0, 10)}
                      </Text>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        生成于 {dayjs(r.generated_at).format("MM-DD HH:mm")}
                      </Text>
                    </Space>
                  </div>
                </div>
                <Space onClick={(e) => e.stopPropagation()}>
                  <Button size="small" icon={<DownloadOutlined />}
                    onClick={() => handleDownload(r.id, "docx")}>Word</Button>
                </Space>
              </div>
            </Card>
          )}
        />
      ) : (
        <Empty description={`暂无${reportType === "weekly" ? "周报" : "月报"}`}>
          <Button type="primary" onClick={handleGenerate} loading={generating}>
            立即生成
          </Button>
        </Empty>
      )}

      {/* 报告详情弹窗 */}
      <Modal
        title={detail?.title}
        open={!!detailId}
        onCancel={() => setDetailId(null)}
        footer={detail ? [
          <Button key="word" icon={<DownloadOutlined />}
            onClick={() => handleDownload(detail.id, "docx")}>下载 Word</Button>,
          <Button key="close" type="primary" onClick={() => setDetailId(null)}>关闭</Button>,
        ] : null}
        width={800}
        style={{ top: 20 }}
      >
        {detailLoading ? (
          <Skeleton active />
        ) : detail ? (
          <div>
            <Descriptions size="small" column={2} style={{ marginBottom: 16 }}>
              <Descriptions.Item label="类型">
                <Tag>{detail.stats?.report_type === "monthly" ? "月报" : "周报"}</Tag>
              </Descriptions.Item>
              <Descriptions.Item label="生成时间">
                {dayjs(detail.generated_at).format("YYYY-MM-DD HH:mm")}
              </Descriptions.Item>
            </Descriptions>
            {detail.stats && (
              <Card size="small" title={<><BarChartOutlined /> 关键数据</>} style={{ marginBottom: 16 }}>
                <Descriptions size="small" column={3}>
                  <Descriptions.Item label="总帖子">{detail.stats.total_posts}</Descriptions.Item>
                  <Descriptions.Item label="信科院">{detail.stats.xinke_posts}</Descriptions.Item>
                  <Descriptions.Item label="告警">{detail.stats.alert_count}</Descriptions.Item>
                </Descriptions>
              </Card>
            )}
            <Card size="small" title="摘要">
              <div className="markdown-body" style={{ fontSize: 14, lineHeight: 1.7 }}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{detail.summary || ""}</ReactMarkdown>
              </div>
            </Card>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

export default ReportsPage;
