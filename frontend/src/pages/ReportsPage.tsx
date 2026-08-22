/**
 * 报告中心 — 日报、事件周报与月报的统一查阅入口。
 * Author: Rahab
 */

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Card, Typography, Button, Space, Tag, List, Skeleton, Empty, Modal, Descriptions, message, Segmented, Grid,
} from "antd";
import {
  FileTextOutlined, DownloadOutlined, ReloadOutlined,
  MailOutlined, CalendarOutlined, BarChartOutlined, WarningOutlined,
} from "@ant-design/icons";
import dayjs from "dayjs";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  downloadAuthenticated,
  fetchReports,
  fetchReportDetail,
  generateReport,
} from "../api/client";
import type { ReportItem } from "../api/client";

const { Text, Title } = Typography;
const { useBreakpoint } = Grid;

const REPORT_META = {
  daily: { label: "日报", color: "cyan" },
  weekly: { label: "周报", color: "blue" },
  monthly: { label: "月报", color: "purple" },
} as const;

function getReportMeta(reportType: string) {
  return REPORT_META[reportType as keyof typeof REPORT_META] ?? REPORT_META.weekly;
}

function ReportsPage() {
  const screens = useBreakpoint();
  const queryClient = useQueryClient();
  const [reportType, setReportType] = useState<string>("weekly");
  const [detailId, setDetailId] = useState<number | null>(null);
  const [generating, setGenerating] = useState(false);
  const [page, setPage] = useState(1);

  const { data, isLoading } = useQuery({
    queryKey: ["reports", reportType, page],
    queryFn: () => fetchReports(reportType, page),
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["report-detail", detailId],
    queryFn: () => fetchReportDetail(detailId!),
    enabled: !!detailId,
  });

  const handleGenerate = async () => {
    if (reportType === "daily") return;
    setGenerating(true);
    try {
      await generateReport(reportType);
      message.success("生成任务已提交，完成后会出现在列表中");
      queryClient.invalidateQueries({ queryKey: ["reports"] });
    } catch {
      message.error("生成失败，请重试");
    } finally {
      setGenerating(false);
    }
  };

  const handleDownload = async (
    reportId: number,
    fmt: "docx" | "pdf",
  ) => {
    try {
      await downloadAuthenticated(
        `/api/v1/reports/${reportId}/download/${fmt}`,
        `舆情报告-${reportId}.${fmt}`,
      );
    } catch (error) {
      message.error(error instanceof Error ? error.message : "下载失败");
    }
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
            onChange={(v) => {
              setReportType(v as string);
              setPage(1);
            }}
            options={[
              { label: "日报", value: "daily" },
              { label: "周报", value: "weekly" },
              { label: "月报", value: "monthly" },
            ]}
          />
          {reportType !== "daily" ? (
            <Button
              type="primary"
              icon={<ReloadOutlined />}
              onClick={handleGenerate}
              loading={generating}
            >
              生成{getReportMeta(reportType).label}
            </Button>
          ) : null}
        </Space>
      </div>

      <Text type="secondary" style={{ display: "block", marginBottom: 16 }}>
        日报每天 08:15 汇总前一日重点，周报和月报按周期自动生成；投递失败会由后台任务继续重试。
      </Text>

      {isLoading ? (
        <Skeleton active paragraph={{ rows: 4 }} />
      ) : data && data.items.length > 0 ? (
        <List
          dataSource={data.items}
          pagination={{
            current: page,
            pageSize: 10,
            total: data.total,
            onChange: setPage,
            showSizeChanger: false,
          }}
          renderItem={(r: ReportItem) => (
            <Card
              hoverable
              style={{ marginBottom: 12 }}
              onClick={() => setDetailId(r.id)}
            >
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 8 }}>
                <div style={{ flex: 1 }}>
                  <Space size={[4, 6]} wrap>
                    <Tag color={getReportMeta(r.report_type).color}>
                      {getReportMeta(r.report_type).label}
                    </Tag>
                    <Tag>v{r.version}</Tag>
                    {r.event_count > 0 ? (
                      <Tag icon={<BarChartOutlined />}>{r.event_count} 个事件</Tag>
                    ) : null}
                    {r.attention_event_count > 0 ? (
                      <Tag color="orange" icon={<WarningOutlined />}>
                        {r.attention_event_count} 个需关注
                      </Tag>
                    ) : null}
                    {r.delivery.failed > 0 ? (
                      <Tag color="red" icon={<MailOutlined />}>
                        {r.delivery.failed} 个投递待重试
                      </Tag>
                    ) : r.delivery.sent > 0 ? (
                      <Tag color="green" icon={<MailOutlined />}>
                        已发送 {r.delivery.sent}
                      </Tag>
                    ) : null}
                    {r.delivery.cancelled > 0 ? (
                      <Tag icon={<MailOutlined />}>
                        已取消 {r.delivery.cancelled}
                      </Tag>
                    ) : null}
                  </Space>
                  <Text strong style={{ display: "block", marginTop: 4 }}>{r.title}</Text>
                  <Text type="secondary">{r.summary?.slice(0, 120)}</Text>
                  <div style={{ marginTop: 4 }}>
                    <Space size="small" wrap>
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
                {r.report_type !== "daily" ? (
                  <Space onClick={(e) => e.stopPropagation()}>
                    <Button size="small" icon={<DownloadOutlined />}
                      onClick={() => handleDownload(r.id, "docx")}>Word</Button>
                  </Space>
                ) : null}
              </div>
            </Card>
          )}
        />
      ) : (
        <Empty description={`暂无${getReportMeta(reportType).label}`}>
          {reportType !== "daily" ? (
            <Button type="primary" onClick={handleGenerate} loading={generating}>
              立即生成
            </Button>
          ) : null}
        </Empty>
      )}

      {/* 报告详情弹窗 */}
      <Modal
        title={detail?.title}
        open={!!detailId}
        onCancel={() => setDetailId(null)}
        footer={detail ? [
          ...(detail.report_type !== "daily" ? [
            <Button key="word" icon={<DownloadOutlined />}
              onClick={() => handleDownload(detail.id, "docx")}>下载 Word</Button>,
          ] : []),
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
                <Tag color={getReportMeta(detail.report_type).color}>
                  {getReportMeta(detail.report_type).label}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label="报告版本">v{detail.version}</Descriptions.Item>
              <Descriptions.Item label="生成时间">
                {dayjs(detail.generated_at).format("YYYY-MM-DD HH:mm")}
              </Descriptions.Item>
              <Descriptions.Item label="投递状态">
                <Space size="small" wrap>
                  {detail.delivery.failed > 0 ? (
                    <Text type="danger">{detail.delivery.failed} 个失败，系统将自动重试</Text>
                  ) : null}
                  {detail.delivery.sent > 0 ? (
                    <Text type="success">已送达 {detail.delivery.sent} 人</Text>
                  ) : null}
                  {detail.delivery.cancelled > 0 ? (
                    <Text type="secondary">已取消 {detail.delivery.cancelled} 人</Text>
                  ) : null}
                  {detail.delivery.failed === 0
                    && detail.delivery.sent === 0
                    && detail.delivery.cancelled === 0
                    ? "未配置收件人"
                    : null}
                </Space>
              </Descriptions.Item>
            </Descriptions>
            {detail.stats && (
              <Card size="small" title={<><BarChartOutlined /> 关键数据</>} style={{ marginBottom: 16 }}>
                <Descriptions size="small" column={screens.xs ? 2 : 4}>
                  <Descriptions.Item label="事件">{detail.stats.event_count ?? 0}</Descriptions.Item>
                  <Descriptions.Item label="重点事件">{detail.stats.attention_event_count ?? 0}</Descriptions.Item>
                  <Descriptions.Item label="帖子">{detail.stats.total_posts ?? 0}</Descriptions.Item>
                  <Descriptions.Item label="信科院">{detail.stats.xinke_posts ?? 0}</Descriptions.Item>
                </Descriptions>
              </Card>
            )}
            <Card size="small" title="报告正文">
              <div className="markdown-body" style={{ fontSize: 14, lineHeight: 1.7 }}>
                <ReactMarkdown remarkPlugins={[remarkGfm]}>
                  {detail.full_content || detail.summary || ""}
                </ReactMarkdown>
              </div>
            </Card>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}

export default ReportsPage;
