"""
报告生成服务 — 生成格式化的 Word (.docx) 周报/月报，可转为 PDF。
Author: Rahab
"""

import logging
import shutil
# 仅调用解析后的 LibreOffice 可执行文件，不启用 shell。
import subprocess  # nosec B404
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from sqlalchemy import select, func, desc, case
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.post import Comment, Post
from app.models.alert import Alert
from app.models.event import PublicOpinionEvent
from app.models.event_alert import EventAlert
from app.models.system import Report
from app.services.event_briefing import build_event_briefing
from app.services.llm import _chat

logger = logging.getLogger(__name__)

REPORTS_DIR = Path(__file__).parent.parent.parent / "reports"


# ============================================================
# 报告结构定义
# ============================================================

REPORT_SECTIONS = [
    ("封面", "cover"),
    ("摘要", "summary"),
    ("数据概览", "overview"),
    ("情感分析", "sentiment"),
    ("热门话题", "topics"),
    ("风险告警", "alerts"),
    ("信科院聚焦", "xinke_focus"),
    ("AI 综合分析", "ai_analysis"),
    ("附录: 热帖列表", "appendix"),
]


# ============================================================
# Word 文档生成
# ============================================================

class ReportBuilder:
    """Word 报告构建器，基于 python-docx。"""

    def __init__(self, report_type: str, period_start: datetime, period_end: datetime):
        self.report_type = report_type  # "weekly" or "monthly"
        self.period_start = period_start
        self.period_end = period_end
        self.doc = Document()

        # 页面设置
        section = self.doc.sections[0]
        section.page_width = Cm(21)
        section.page_height = Cm(29.7)
        section.top_margin = Cm(2.54)
        section.bottom_margin = Cm(2.54)
        section.left_margin = Cm(3.18)
        section.right_margin = Cm(3.18)

        # 默认字体
        style = self.doc.styles["Normal"]
        font = style.font
        font.name = "宋体"
        font.size = Pt(11)
        style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    def add_cover(self, stats: dict):
        """封面页。"""
        # 空行推到页面中间
        for _ in range(6):
            self.doc.add_paragraph()

        title = "哆啦校圈舆情监测"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(title)
        run.font.size = Pt(28)
        run.font.bold = True
        run.font.color.rgb = RGBColor(0x1a, 0x56, 0xdb)

        subtitle = "信息科学学院专用"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(subtitle)
        run.font.size = Pt(16)
        run.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

        self.doc.add_paragraph()

        report_label = "周度报告" if self.report_type == "weekly" else "月度报告"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(report_label)
        run.font.size = Pt(22)
        run.font.bold = True

        self.doc.add_paragraph()

        period_text = f"{self.period_start.strftime('%Y年%m月%d日')} — {self.period_end.strftime('%Y年%m月%d日')}"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(period_text)
        run.font.size = Pt(14)
        run.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

        self.doc.add_paragraph()
        self.doc.add_paragraph()

        gen_text = f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run(gen_text)
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0xaa, 0xaa, 0xaa)

        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.add_run("哆啦校圈舆情监测系统 · 自动生成")
        run.font.size = Pt(10)
        run.font.color.rgb = RGBColor(0xaa, 0xaa, 0xaa)

        self.doc.add_page_break()

    def add_heading(self, text: str, level: int = 1):
        """添加带格式的标题。"""
        heading = self.doc.add_heading(text, level=level)
        for run in heading.runs:
            run.font.color.rgb = RGBColor(0x1a, 0x56, 0xdb)

    def add_summary(self, summary_text: str):
        """AI 摘要。"""
        self.add_heading("摘要", 1)
        p = self.doc.add_paragraph()
        p.paragraph_format.first_line_indent = Cm(0.74)
        p.paragraph_format.line_spacing = 1.5
        run = p.add_run(summary_text)
        run.font.size = Pt(11)

    def add_overview_table(self, stats: dict):
        """关键指标表格。"""
        self.add_heading("数据概览", 1)

        table = self.doc.add_table(rows=6, cols=2, style="Table Grid")
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        data = [
            ("总帖子数", f"{stats.get('total_posts', 0)} 条"),
            ("新增帖子", f"{stats.get('new_posts', 0)} 条"),
            ("总评论数", f"{stats.get('total_comments', 0)} 条"),
            ("信科院相关", f"{stats.get('xinke_posts', 0)} 条"),
            ("告警总数", f"{stats.get('alert_count', 0)} 条 (严重: {stats.get('critical_alerts', 0)})"),
            ("活跃话题", f"{stats.get('active_topics', 0)} 个"),
        ]

        for i, (label, value) in enumerate(data):
            row = table.rows[i]
            row.cells[0].text = label
            row.cells[1].text = value
            # 左列加粗
            for p in row.cells[0].paragraphs:
                for run in p.runs:
                    run.font.bold = True

        self.doc.add_paragraph()

    def add_sentiment_section(self, stats: dict):
        """情感分析章节。"""
        self.add_heading("情感分析", 1)

        sentiment = stats.get("sentiment_distribution", {})
        total = sum(sentiment.values()) or 1

        labels = {"positive": "正面 😊", "negative": "负面 😟", "neutral": "中性 😐", "urgent": "紧急 🚨", "unknown": "未分析"}
        for key, label in labels.items():
            count = sentiment.get(key, 0)
            pct = count / total * 100
            p = self.doc.add_paragraph()
            p.paragraph_format.line_spacing = 1.3
            run = p.add_run(f"{label}: {count} 条 ({pct:.1f}%)")

        # 情感趋势简述
        trend_desc = stats.get("sentiment_trend_description", "")
        if trend_desc:
            self.doc.add_paragraph()
            p = self.doc.add_paragraph()
            p.add_run("趋势分析: ").font.bold = True
            p.add_run(trend_desc)

    def add_topics_section(self, stats: dict):
        """热门话题排行。"""
        self.add_heading("热门话题", 1)

        topics = stats.get("top_topics", [])
        if not topics:
            self.doc.add_paragraph("(暂无话题数据)")
            return

        table = self.doc.add_table(rows=len(topics) + 1, cols=3, style="Table Grid")
        table.alignment = WD_TABLE_ALIGNMENT.CENTER

        headers = ["排名", "话题", "帖子数"]
        for i, h in enumerate(headers):
            cell = table.rows[0].cells[i]
            cell.text = h
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.bold = True

        for rank, t in enumerate(topics, 1):
            table.rows[rank].cells[0].text = str(rank)
            table.rows[rank].cells[1].text = t.get("name", "未知")
            table.rows[rank].cells[2].text = str(t.get("count", 0))

        self.doc.add_paragraph()

    def add_alerts_section(self, stats: dict):
        """风险告警章节。"""
        self.add_heading("风险告警", 1)

        alert_count = stats.get("alert_count", 0)
        critical = stats.get("critical_alerts", 0)
        high = stats.get("high_alerts", 0)

        p = self.doc.add_paragraph()
        p.add_run(f"本周期共触发 {alert_count} 条告警").font.bold = True

        p = self.doc.add_paragraph()
        p.add_run(f"  严重 (Critical): {critical} 条")
        p = self.doc.add_paragraph()
        p.add_run(f"  高风险 (High): {high} 条")

        recent_alerts = stats.get("alert_details", [])
        if recent_alerts:
            self.doc.add_paragraph()
            self.doc.add_paragraph("告警明细:").runs[0].font.bold = True
            for a in recent_alerts[:10]:
                severity_label = {"critical": "严重", "high": "高", "medium": "中", "low": "低"}.get(a.get("severity", ""), "")
                p = self.doc.add_paragraph()
                p.add_run(f"[{severity_label}] {a.get('title', '')}")

    def add_xinke_focus(self, stats: dict):
        """信科院聚焦章节。"""
        self.add_heading("信科院聚焦", 1)

        xinke_total = stats.get("xinke_posts", 0)
        p = self.doc.add_paragraph()
        p.add_run(f"本周期信科院相关帖子共 {xinke_total} 条。").font.bold = True

        xinke_posts = stats.get("xinke_post_details", [])
        if xinke_posts:
            self.doc.add_paragraph()
            for post in xinke_posts[:10]:
                p = self.doc.add_paragraph()
                p.paragraph_format.line_spacing = 1.4
                time_str = post.get("createtime", "")[:10] if post.get("createtime") else ""
                p.add_run(f"[{time_str}] ").font.size = Pt(9)
                content = post.get("content", "")[:150]
                p.add_run(content)
                if post.get("risk_level") and post["risk_level"] != "none":
                    p.add_run(f"  ⚠ {post['risk_level']}").font.color.rgb = RGBColor(0xe7, 0x4c, 0x3c)
        else:
            self.doc.add_paragraph("(本周期暂无信科院相关帖子)")

    def add_event_section(self, stats: dict):
        """添加学院优先的事件研判与证据索引。"""
        self.add_heading("重点事件研判", 1)
        events = stats.get("events", [])
        if not events:
            self.doc.add_paragraph("本周期未形成新的重点舆情事件。")
            return
        for index, event in enumerate(events[:10], 1):
            self.add_heading(
                f"{index}. [{event['risk_label']}] {event['title']}",
                2,
            )
            self.doc.add_paragraph(event["conclusion"])
            self.doc.add_paragraph(
                f"阶段：{event['stage_label']}；证据：{event['evidence_count']} 条；"
                f"事件编号：#{event['id']}"
            )

    def add_ai_analysis(self, stats: dict):
        """LLM 综合分析和建议。"""
        self.add_heading("AI 综合分析", 1)

        # 调用 LLM 生成分析文字
        prompt = self._build_analysis_prompt(stats)
        try:
            analysis = _chat(
                system_prompt="你是校园舆情分析专家。请用专业中文撰写舆情分析报告的综合分析章节。",
                user_message=prompt,
                max_tokens=1500,
                temperature=0.5,
            )
        except Exception as e:
            logger.error(f"LLM 综合分析生成失败: {e}")
            analysis = "(AI 分析暂时不可用)"

        paragraphs = analysis.split("\n")
        for para_text in paragraphs:
            para_text = para_text.strip()
            if not para_text:
                continue
            if para_text.startswith("##") or para_text.startswith("###"):
                self.add_heading(para_text.lstrip("#").strip(), 2 if para_text.startswith("##") else 3)
            else:
                p = self.doc.add_paragraph()
                p.paragraph_format.first_line_indent = Cm(0.74)
                p.paragraph_format.line_spacing = 1.5
                p.add_run(para_text)

    def add_appendix(self, stats: dict):
        """附录: 热帖列表。"""
        self.add_heading("附录: 热帖列表", 1)

        hot_posts = stats.get("hot_post_details", [])
        if not hot_posts:
            self.doc.add_paragraph("(暂无数据)")
            return

        table = self.doc.add_table(rows=len(hot_posts) + 1, cols=4, style="Table Grid")
        headers = ["排名", "帖子内容", "热度", "评论/点赞"]
        for i, h in enumerate(headers):
            cell = table.rows[0].cells[i]
            cell.text = h
            for p in cell.paragraphs:
                for run in p.runs:
                    run.font.bold = True

        for rank, post in enumerate(hot_posts[:20], 1):
            table.rows[rank].cells[0].text = str(rank)
            table.rows[rank].cells[1].text = (post.get("content", "") or "")[:80]
            table.rows[rank].cells[2].text = str(post.get("hot", 0))
            table.rows[rank].cells[3].text = f"{post.get('commentsum', 0)}/{post.get('zansum', 0)}"

    def _build_analysis_prompt(self, stats: dict) -> str:
        """构建 LLM 分析提示词。"""
        period_label = "周度" if self.report_type == "weekly" else "月度"
        return f"""
请基于以下数据，撰写一份{period_label}校园舆情综合分析。包含:

1. 总体评价: 本周期校园舆情整体态势如何
2. 热点分析: 最受关注的话题是什么，为什么
3. 情感趋势: 正负面情绪的分布和变化
4. 风险警示: 需要关注的风险点
5. 对信息科学学院(信科院)的建议

数据:
- 周期: {self.period_start.strftime('%Y-%m-%d')} 至 {self.period_end.strftime('%Y-%m-%d')}
- 总帖子: {stats.get('total_posts', 0)} 条, 其中信科院相关: {stats.get('xinke_posts', 0)} 条
- 情感分布: {stats.get('sentiment_distribution', {})}
- 告警: 共 {stats.get('alert_count', 0)} 条, 严重 {stats.get('critical_alerts', 0)} 条
- 热门话题: {stats.get('top_topics', [])}

请用中文输出，分点论述，语气专业但不过于生硬。控制在 800 字以内。
"""

    def save(self, filepath: Path) -> Path:
        """保存 Word 文档。"""
        filepath.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(str(filepath))
        logger.info(f"报告已保存: {filepath}")
        return filepath


def convert_to_pdf(docx_path: Path, pdf_path: Path) -> Optional[Path]:
    """
    将 Word 文档转为 PDF。
    优先使用 LibreOffice，其次尝试 Word。
    """
    # 方案 A: LibreOffice headless
    libreoffice_path = shutil.which("libreoffice")
    if libreoffice_path is None:
        logger.warning("LibreOffice 不可用，跳过 PDF 转换")
        return None
    try:
        # 可执行文件已解析为绝对路径，文档路径和参数均由服务端生成。
        result = subprocess.run(  # nosec B603
            [
                libreoffice_path, "--headless", "--convert-to", "pdf",
                "--outdir", str(pdf_path.parent),
                str(docx_path),
            ],
            capture_output=True, timeout=60,
        )
        if result.returncode == 0:
            logger.info(f"PDF 已生成 (LibreOffice): {pdf_path}")
            return pdf_path
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    logger.warning("LibreOffice 转换失败，跳过 PDF 输出")
    return None


# ============================================================
# 报告生成主流程
# ============================================================

async def generate_report(
    db: AsyncSession,
    report_type: str = "weekly",
    *,
    now: datetime | None = None,
    force_new_version: bool = False,
) -> Report:
    """
    生成一份完整的舆情报告。
    1. 从数据库聚合统计数据
    2. 调用 LLM 生成摘要和分析
    3. 构建 Word 文档
    4. 尝试转为 PDF
    5. 存入数据库
    """
    if report_type not in {"weekly", "monthly"}:
        raise ValueError("report_type must be weekly or monthly")
    current = now or datetime.now()
    period_key = (
        current.strftime("%G-W%V")
        if report_type == "weekly"
        else current.strftime("%Y-%m")
    )
    latest_report = await db.scalar(
        select(Report)
        .where(
            Report.report_type == report_type,
            Report.period_key == period_key,
        )
        .order_by(desc(Report.version))
        .limit(1)
    )
    if latest_report is not None and not force_new_version:
        return latest_report
    version = (latest_report.version + 1) if latest_report else 1

    # 确定时间范围
    if report_type == "weekly":
        period_start = current - timedelta(days=7)
    else:
        period_start = current - timedelta(days=30)
    period_end = current

    # 聚合统计数据
    stats = await _aggregate_stats(db, period_start, period_end)

    stats.update({
        "report_type": report_type,
        "period_key": period_key,
        "version": version,
    })
    summary = (
        f"本{report_type == 'weekly' and '周' or '月'}形成 "
        f"{stats['event_count']} 个舆情事件，其中信科院重点事件 "
        f"{stats['college_event_count']} 个，需要关注 "
        f"{stats['attention_event_count']} 个。系统已按事件归并原帖证据。"
    )

    # 构建 Word 文档
    builder = ReportBuilder(report_type, period_start, period_end)
    builder.add_cover(stats)
    builder.add_summary(summary)
    builder.add_overview_table(stats)
    builder.add_sentiment_section(stats)
    builder.add_topics_section(stats)
    builder.add_alerts_section(stats)
    builder.add_xinke_focus(stats)
    builder.add_event_section(stats)
    builder.add_appendix(stats)

    # 保存
    reports_dir = REPORTS_DIR
    filename = f"duola_{report_type}_{period_start.strftime('%Y%m%d')}_{period_end.strftime('%Y%m%d')}"
    docx_path = reports_dir / f"{filename}.docx"
    builder.save(docx_path)

    # 尝试转 PDF
    pdf_path = reports_dir / f"{filename}.pdf"
    pdf_result = convert_to_pdf(docx_path, pdf_path)

    # 存入数据库
    markdown = _build_report_markdown(
        report_type,
        period_start,
        period_end,
        summary,
        stats,
    )
    file_lines = f"\n\n## 报告文件\nWord: {docx_path}"
    if pdf_result:
        file_lines += f"\nPDF: {pdf_path}"
    report = Report(
        report_type=report_type,
        period_key=period_key,
        version=version,
        content_format="event_markdown",
        generation_status="ready",
        period_start=period_start,
        period_end=period_end,
        title=(
            f"信息科学学院舆情{report_type == 'weekly' and '周报' or '月报'} "
            f"({period_start.strftime('%m.%d')}-{period_end.strftime('%m.%d')}) v{version}"
        ),
        summary=summary,
        full_content=markdown + file_lines,
        stats=stats,
    )
    db.add(report)
    await db.commit()

    return report


def _build_report_markdown(
    report_type: str,
    period_start: datetime,
    period_end: datetime,
    summary: str,
    stats: dict,
) -> str:
    """构建可直接在前端阅读的事件级报告正文。"""
    label = "周报" if report_type == "weekly" else "月报"
    lines = [
        f"# 信息科学学院舆情{label}",
        "",
        f"> {period_start:%Y-%m-%d} 至 {period_end:%Y-%m-%d}",
        "",
        "## 总体结论",
        summary,
        "",
        "## 重点事件",
    ]
    if not stats.get("events"):
        lines.append("本周期未形成新的重点舆情事件。")
    for index, event in enumerate(stats.get("events", []), 1):
        lines.extend([
            "",
            f"### {index}. [{event['risk_label']}] {event['title']}",
            event["conclusion"],
            f"- 阶段：{event['stage_label']}",
            f"- 证据：{event['evidence_count']} 条",
            f"- [查看事件时间线与证据]({event['event_url']})",
        ])
    lines.extend([
        "",
        "## 数据说明",
        f"本期帖子 {stats.get('total_posts', 0)} 条；已完成分析 {stats.get('analyzed_posts', 0)} 条，待分析 {stats.get('pending_posts', 0)} 条。",
        "未分析内容不等于无风险；事件指标反映生成时的最新状态，不能据此还原过去时点的全部判断。",
        "本报告由本地事件、指标快照和原帖证据自动生成，不替代人工事实认定。",
    ])
    return "\n".join(lines)


async def _aggregate_stats(
    db: AsyncSession,
    period_start: datetime,
    period_end: datetime,
) -> dict:
    """从数据库聚合报告所需的全部统计数据。"""
    stats = {}

    # 帖子总数
    r = await db.execute(
        select(func.count(Post.id)).where(
            Post.createtime.between(period_start, period_end)
        )
    )
    stats["total_posts"] = r.scalar() or 0
    stats["analyzed_posts"] = await db.scalar(select(func.count(Post.id)).where(
        Post.createtime.between(period_start, period_end),
        Post.ai_analyzed_at.isnot(None),
    )) or 0
    stats["pending_posts"] = stats["total_posts"] - stats["analyzed_posts"]

    # 信科院相关
    r = await db.execute(
        select(func.count(Post.id)).where(
            Post.createtime.between(period_start, period_end),
            Post.is_xinke_relevant == True,
        )
    )
    stats["xinke_posts"] = r.scalar() or 0

    # 总评论
    r = await db.execute(
        select(func.count(Comment.id)).where(
            Comment.createtime.between(period_start, period_end)
        )
    )
    stats["total_comments"] = r.scalar() or 0

    # 情感分布
    sentiment_rows = await db.execute(
        select(Post.sentiment_label, func.count(Post.id))
        .where(Post.createtime.between(period_start, period_end))
        .group_by(Post.sentiment_label)
    )
    stats["sentiment_distribution"] = {r[0]: r[1] for r in sentiment_rows.all()}

    # 热门话题
    topic_rows = await db.execute(
        select(Post.topic_name, func.count(Post.id))
        .where(
            Post.createtime.between(period_start, period_end),
            Post.topic_name.isnot(None),
        )
        .group_by(Post.topic_name)
        .order_by(desc(func.count(Post.id)))
        .limit(10)
    )
    stats["top_topics"] = [{"name": r[0], "count": r[1]} for r in topic_rows.all()]
    stats["active_topics"] = len(stats["top_topics"])

    # 告警
    r = await db.execute(
        select(func.count(Alert.id)).where(
            Alert.triggered_at.between(period_start, period_end)
        )
    )
    stats["alert_count"] = r.scalar() or 0

    r = await db.execute(
        select(func.count(Alert.id)).where(
            Alert.triggered_at.between(period_start, period_end),
            Alert.severity == "critical",
        )
    )
    stats["critical_alerts"] = r.scalar() or 0

    r = await db.execute(
        select(func.count(Alert.id)).where(
            Alert.triggered_at.between(period_start, period_end),
            Alert.severity == "high",
        )
    )
    stats["high_alerts"] = r.scalar() or 0

    # 告警详情
    alert_rows = await db.execute(
        select(Alert).where(
            Alert.triggered_at.between(period_start, period_end),
        ).order_by(desc(Alert.triggered_at)).limit(20)
    )
    stats["alert_details"] = [
        {"title": a.title, "severity": a.severity}
        for a in alert_rows.scalars().all()
    ]

    # 新增帖子数
    r = await db.execute(
        select(func.count(Post.id)).where(
            Post.first_crawled_at.between(period_start, period_end),
        )
    )
    stats["new_posts"] = r.scalar() or 0

    # 热帖
    hot_rows = await db.execute(
        select(Post).where(
            Post.createtime.between(period_start, period_end),
            Post.is_deleted == False,
        ).order_by(desc(Post.hot)).limit(20)
    )
    stats["hot_post_details"] = [
        {
            "content": p.name,
            "hot": p.hot,
            "commentsum": p.commentsum,
            "zansum": p.zansum,
        }
        for p in hot_rows.scalars().all()
    ]

    # 信科院帖子详情
    xinke_rows = await db.execute(
        select(Post)
        .where(
            Post.createtime.between(period_start, period_end),
            Post.is_xinke_relevant == True,
        )
        .order_by(desc(Post.createtime))
        .limit(20)
    )
    stats["xinke_post_details"] = [
        {
            "content": p.name[:200],
            "createtime": p.createtime.isoformat() if p.createtime else None,
            "risk_level": p.risk_level,
        }
        for p in xinke_rows.scalars().all()
    ]

    # 事件是周期报告的主体：持续事件只要在周期内仍有活动就纳入。
    event_rows = await db.execute(
        select(PublicOpinionEvent)
        .where(
            PublicOpinionEvent.first_seen_at <= period_end,
            PublicOpinionEvent.last_activity_at >= period_start,
        )
        .order_by(
            desc(case(
                (PublicOpinionEvent.risk_level == "critical", 4),
                (PublicOpinionEvent.risk_level == "high", 3),
                (PublicOpinionEvent.risk_level == "medium", 2),
                (PublicOpinionEvent.risk_level == "low", 1),
                else_=0,
            )),
            desc(PublicOpinionEvent.college_relevance),
            desc(PublicOpinionEvent.burst_score),
            desc(PublicOpinionEvent.last_activity_at),
        )
        .limit(20)
    )
    events = list(event_rows.scalars().all())
    event_ids = [event.id for event in events]
    attention_ids: set[int] = set()
    if event_ids:
        attention_rows = await db.execute(
            select(EventAlert.event_id).where(
                EventAlert.event_id.in_(event_ids),
                EventAlert.status.in_({"new", "acknowledged"}),
                EventAlert.severity.in_({"critical", "high"}),
            )
        )
        attention_ids = set(attention_rows.scalars().all())

    event_details = []
    for event in events:
        briefing = await build_event_briefing(db, event.id, now=period_end)
        if briefing is None:
            continue
        event_details.append({
            "id": event.id,
            "title": event.title,
            "summary": event.summary,
            "event_url": briefing["event_url"],
            "risk_level": briefing["risk_level"],
            "risk_label": briefing["risk_label"],
            "stage": briefing["stage"],
            "stage_label": briefing["stage_label"],
            "conclusion": briefing["conclusion"],
            "college_relevance": event.college_relevance,
            "evidence_count": len(briefing["citations"]),
            "citations": briefing["citations"][:5],
            "needs_attention": event.id in attention_ids,
        })
    stats["event_count"] = len(event_details)
    stats["college_event_count"] = sum(
        item["college_relevance"] >= 0.5 for item in event_details
    )
    stats["attention_event_count"] = len(attention_ids)
    stats["events"] = event_details

    return stats
