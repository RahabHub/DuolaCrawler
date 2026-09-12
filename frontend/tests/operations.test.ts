/**
 * 前端关键交互与低值守工作台回归测试。
 * Author: Rahab
 */

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import {
  classifyEventAlert,
  summarizeEventAlerts,
} from "../src/features/operations.ts";

test("only unresolved critical alerts require an immediate decision", () => {
  assert.equal(
    classifyEventAlert({ severity: "critical", status: "new" }),
    "decision",
  );
  assert.equal(
    classifyEventAlert({ severity: "medium", status: "new" }),
    "automated",
  );
  assert.equal(
    classifyEventAlert({ severity: "critical", status: "resolved" }),
    "closed",
  );
});

test("queue summary separates human work from automated monitoring", () => {
  const summary = summarizeEventAlerts([
    { severity: "critical", status: "new" },
    { severity: "high", status: "acknowledged" },
    { severity: "medium", status: "new" },
    { severity: "high", status: "resolved" },
  ]);

  assert.deepEqual(summary, {
    decisions: 1,
    reviews: 1,
    automated: 1,
    closed: 1,
  });
});

test("alert desk defaults to the event-level attention queue", async () => {
  const source = await readFile(
    new URL("../src/pages/AlertCenterPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /fetchEventAlerts/);
  assert.match(source, /attention_only:\s*true/);
  assert.match(source, /系统自动监测/);
});

test("dashboard foregrounds school-wide events and the upstream ranking", async () => {
  const source = await readFile(
    new URL("../src/pages/DashboardPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /fetchEventAlerts/);
  assert.match(source, /fetchEvents/);
  assert.match(source, /fetchHotRanking/);
  assert.match(source, /无需持续值守/);
  assert.match(source, /全校重点事件/);
  assert.match(source, /校圈实时热榜/);
  assert.match(source, /college_only:\s*false/);
});

test("dashboard requests an exact critical-alert total", async () => {
  const source = await readFile(
    new URL("../src/pages/DashboardPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /severity:\s*"critical"/);
  assert.match(source, /criticalAttention\.data\?\.total/);
});

test("dashboard surfaces collection degradation and automatic recovery", async () => {
  const source = await readFile(
    new URL("../src/pages/DashboardPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /fetchSystemHealth/);
  assert.match(source, /自动采集暂时降级/);
  assert.match(source, /retry_at/);
  assert.match(source, /consecutive_failures/);
});

test("event detail presents a traceable local briefing", async () => {
  const source = await readFile(
    new URL("../src/pages/EventDetailPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /fetchEventBriefing/);
  assert.match(source, /研判结论/);
  assert.match(source, /key_turning_points/);
  assert.match(source, /citation\.url/);
});

test("agent chat keeps event context and renders structured citations", async () => {
  const [eventSource, agentSource, clientSource] = await Promise.all([
    readFile(new URL("../src/pages/EventDetailPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/pages/AgentChatPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(eventSource, /\/agent\?event_id=/);
  assert.match(agentSource, /useSearchParams/);
  assert.match(agentSource, /data\.citations/);
  assert.match(agentSource, /citation\.url/);
  assert.match(clientSource, /event_id:\s*eventId/);
});

test("report center presents daily briefs, event coverage and delivery health", async () => {
  const [pageSource, clientSource] = await Promise.all([
    readFile(new URL("../src/pages/ReportsPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(pageSource, /label:\s*"日报",\s*value:\s*"daily"/);
  assert.match(pageSource, /event_count/);
  assert.match(pageSource, /delivery\.failed/);
  assert.match(pageSource, /delivery\.cancelled/);
  assert.match(pageSource, /detail\.full_content/);
  assert.match(clientSource, /cancelled:\s*number/);
  assert.match(clientSource, /attention_event_count/);
  assert.match(clientSource, /delivery:\s*ReportDeliverySummary/);
});

test("event page exposes propagation mining and dashboard watches backups", async () => {
  const [eventSource, dashboardSource, clientSource, viteSource, chartSource] = await Promise.all([
    readFile(new URL("../src/pages/EventDetailPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/pages/DashboardPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
    readFile(new URL("../vite.config.ts", import.meta.url), "utf8"),
    readFile(new URL("../src/components/LineChart.tsx", import.meta.url), "utf8"),
  ]);

  assert.match(eventSource, /briefing\.data\.entities/);
  assert.match(eventSource, /source_distribution/);
  assert.match(eventSource, /propagation_path/);
  assert.match(dashboardSource, /backup\.status/);
  assert.match(clientSource, /operational_status/);
  assert.match(viteSource, /manualChunks/);
  assert.match(chartSource, /echarts\/core/);
  assert.match(chartSource, /LineChart/);
});

test("line chart unwraps the CommonJS default export before rendering", async () => {
  const source = await readFile(
    new URL("../src/components/LineChart.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /ReactEChartsCoreImport/);
  assert.match(source, /\.default\s*\?\?/);
});

test("production build uses the same origin for API requests", async () => {
  const productionEnv = await readFile(
    new URL("../.env.production", import.meta.url),
    "utf8",
  );

  assert.equal(productionEnv.trim(), "VITE_API_BASE_URL=");
});

test("post detail keeps stored media URLs on the current origin", async () => {
  const source = await readFile(
    new URL("../src/pages/PostDetailPage.tsx", import.meta.url),
    "utf8",
  );

  assert.doesNotMatch(source, /http:\/\/localhost:8000/);
  assert.match(source, /`\/\$\{url\}`/);
});

test("agent error recovery initializes its reset action before early return", async () => {
  const source = await readFile(
    new URL("../src/pages/AgentChatPage.tsx", import.meta.url),
    "utf8",
  );

  const resetAction = source.indexOf("const newChat");
  const errorGuard = source.indexOf("if (error)");
  assert.ok(resetAction >= 0);
  assert.ok(errorGuard >= 0);
  assert.ok(resetAction < errorGuard);
});

test("authentication keeps bearer credentials out of browser storage", async () => {
  const clientSource = await readFile(
    new URL("../src/api/client.ts", import.meta.url),
    "utf8",
  );

  assert.doesNotMatch(clientSource, /localStorage/);
  assert.match(clientSource, /credentials:\s*"include"/);
  assert.match(clientSource, /duola_authenticated/);
});

test("settings exposes independent report email subscriptions", async () => {
  const [settingsSource, clientSource] = await Promise.all([
    readFile(new URL("../src/pages/SettingsPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(settingsSource, /邮件订阅/);
  assert.match(settingsSource, /日报邮件/);
  assert.match(settingsSource, /周报邮件/);
  assert.match(settingsSource, /月报邮件/);
  assert.match(settingsSource, /风险告警邮件不受这些开关影响/);
  assert.match(settingsSource, /<Switch/);
  assert.match(settingsSource, /subscriptionsHydrated/);
  assert.match(settingsSource, /me\?\.role === "admin"/);
  assert.match(settingsSource, /me\?\.role === "analyst"/);
  assert.doesNotMatch(settingsSource, /me\?\.role !== "viewer"/);
  assert.match(clientSource, /daily_report_enabled:\s*boolean/);
  assert.match(clientSource, /weekly_report_enabled:\s*boolean/);
  assert.match(clientSource, /monthly_report_enabled:\s*boolean/);
});

test("admin token creation uses a valid role and keeps the one-time token visible", async () => {
  const source = await readFile(
    new URL("../src/pages/SettingsPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /users\/create\?role=viewer/);
  assert.doesNotMatch(source, /users\/create\?role=user/);
  assert.match(source, /createdToken/);
  assert.match(source, /Token 只显示这一次/);
  assert.match(source, /token_preview/);
  assert.doesNotMatch(source, /\bu\.token\b/);
  assert.match(source, /catch \(error\)/);
  assert.match(source, /loading=\{creatingUser\}/);
  assert.match(source, /Token 已创建，请在弹窗中手动复制/);
  assert.match(source, /Token 创建失败/);
  assert.match(source, /closable=\{false\}/);
  assert.match(source, /maskClosable=\{false\}/);
  assert.match(source, /keyboard=\{false\}/);
});

test("post browser restores pagination and filters from the URL after returning", async () => {
  const source = await readFile(
    new URL("../src/pages/PostListPage.tsx", import.meta.url),
    "utf8",
  );

  assert.match(source, /useSearchParams/);
  assert.match(source, /searchParams\.get\("page"\)/);
  assert.match(source, /searchParams\.get\("keyword"\)/);
  assert.match(source, /searchParams\.get\("sentiment"\)/);
  assert.match(source, /searchParams\.get\("risk_level"\)/);
  assert.match(source, /searchParams\.get\("xinke_only"\)/);
  assert.match(source, /setSearchParams/);
  assert.doesNotMatch(source, /const \[page, setPage\] = useState\(1\)/);
});

test("post detail renders reply threads and identifies the post author", async () => {
  const [pageSource, clientSource] = await Promise.all([
    readFile(new URL("../src/pages/PostDetailPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(pageSource, /comment\.replies/);
  assert.match(pageSource, /comment\.is_post_author/);
  assert.match(pageSource, /comment\.reply_to/);
  assert.match(pageSource, /贴主/);
  assert.match(pageSource, /回复/);
  assert.match(clientSource, /interface PostComment/);
  assert.match(clientSource, /reply_to:/);
  assert.match(clientSource, /replies: PostComment\[\]/);
});

test("rule editor persists current values and allows clearing fields", async () => {
  const [page, client] = await Promise.all([
    readFile(new URL("../src/pages/RulesPage.tsx", import.meta.url), "utf8"),
    readFile(new URL("../src/api/client.ts", import.meta.url), "utf8"),
  ]);

  assert.match(page, /form\.setFieldsValue/);
  assert.match(page, /destroyOnHidden/);
  assert.match(page, /queryClient\.refetchQueries/);
  const updateRuleSource = client.slice(
    client.indexOf("export function updateRule"),
    client.indexOf("export function deleteRule"),
  );
  assert.match(updateRuleSource, /v !== undefined && v !== null/);
  assert.doesNotMatch(updateRuleSource, /v !== ""/);
});
