/**
 * 应用入口 — 深色侧栏 + 响应式布局。
 * Author: Rahab
 */

import { lazy, useState, useEffect, Suspense } from "react";
import { BrowserRouter, Routes, Route, NavLink, useLocation, useNavigate } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  ConfigProvider, Layout, Menu, Button, Grid, Dropdown, Space, Typography, Tabs, Drawer,
} from "antd";
import {
  DashboardOutlined, UnorderedListOutlined, RobotOutlined,
  AlertOutlined, MenuFoldOutlined, MenuUnfoldOutlined, LogoutOutlined,
  UserOutlined, SettingOutlined, FileTextOutlined,
  NodeIndexOutlined,
} from "@ant-design/icons";
import zhCN from "antd/locale/zh_CN";
import LoginPage from "./pages/LoginPage";
import PageLoading from "./components/PageLoading";
import { isLoggedIn, fetchMe, logout } from "./api/client";

const DashboardPage = lazy(() => import("./pages/DashboardPage"));
const EventCenterPage = lazy(() => import("./pages/EventCenterPage"));
const EventDetailPage = lazy(() => import("./pages/EventDetailPage"));
const PostListPage = lazy(() => import("./pages/PostListPage"));
const PostDetailPage = lazy(() => import("./pages/PostDetailPage"));
const AgentChatPage = lazy(() => import("./pages/AgentChatPage"));
const AlertCenterPage = lazy(() => import("./pages/AlertCenterPage"));
const SettingsPage = lazy(() => import("./pages/SettingsPage"));
const ReportsPage = lazy(() => import("./pages/ReportsPage"));
const SearchPage = lazy(() => import("./pages/SearchPage"));
const RulesPage = lazy(() => import("./pages/RulesPage"));

const queryClient = new QueryClient();
const { Sider, Content } = Layout;
const { useBreakpoint } = Grid;
const { Text } = Typography;

function AuthGuard({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  if (!isLoggedIn() && location.pathname !== "/login") return <LoginPage />;
  if (isLoggedIn() && location.pathname === "/login") { window.location.href = "/"; return null; }
  return <>{children}</>;
}

function AppLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const screens = useBreakpoint();
  const location = useLocation();
  const navigate = useNavigate();
  const isMobile = !screens.md;
  const [userName, setUserName] = useState("");

  useEffect(() => {
    if (isLoggedIn()) fetchMe().then(u => setUserName(u.nickname || "用户")).catch(() => {});
  }, []);

  const handleLogout = async () => {
    await logout();
    queryClient.clear();
    navigate("/login");
  };

  const menuItems = [
    { key: "/", icon: <DashboardOutlined />, label: <NavLink to="/">态势总览</NavLink> },
    { key: "/events", icon: <NodeIndexOutlined />, label: <NavLink to="/events">事件中心</NavLink> },
    { key: "/posts", icon: <UnorderedListOutlined />, label: <NavLink to="/posts">内容与检索</NavLink> },
    { key: "/agent", icon: <RobotOutlined />, label: <NavLink to="/agent">AI 助手</NavLink> },
    { key: "/alerts", icon: <AlertOutlined />, label: <NavLink to="/alerts">预警与监测</NavLink> },
    { key: "/reports", icon: <FileTextOutlined />, label: <NavLink to="/reports">报告</NavLink> },
    { key: "/settings", icon: <SettingOutlined />, label: <NavLink to="/settings">设置</NavLink> },
  ];

  const routeKey = "/" + location.pathname.split("/")[1];
  const selectedKey = routeKey === "/search" ? "/posts" : routeKey === "/rules" ? "/alerts" : routeKey;
  const workspaceTabs = selectedKey === "/posts" ? [
    { key: "/posts", label: "帖子浏览" },
    { key: "/search", label: "高级检索" },
  ] : selectedKey === "/alerts" ? [
    { key: "/alerts", label: "事件预警" },
    { key: "/rules", label: "我的监测规则" },
  ] : [];

  return (
    <Layout style={{ minHeight: "100vh" }}>
      {/* 深色侧栏 */}
      {!isMobile && (
        <Sider
          collapsible collapsed={collapsed} onCollapse={setCollapsed}
          width={220}
          style={{ background: "var(--color-sidebar-bg)" }}
          trigger={null}
        >
          {/* Logo 区 */}
          <div style={{
            height: 56, display: "flex", alignItems: "center",
            padding: collapsed ? "0 16px" : "0 20px",
            borderBottom: "1px solid rgba(255,255,255,0.08)",
          }}>
            <div style={{
              width: 28, height: 28, borderRadius: 6,
              background: "linear-gradient(135deg, #1a56db, #3b82f6)",
              display: "flex", alignItems: "center", justifyContent: "center",
              color: "#fff", fontWeight: 700, fontSize: 14, flexShrink: 0,
            }}>信</div>
            {!collapsed && (
              <div style={{ marginLeft: 10, lineHeight: 1.2 }}>
                <span style={{ color: "#fff", fontWeight: 650, fontSize: 15, display: "block" }}>舆情研判台</span>
                <span style={{ color: "#87a4b8", fontSize: 10 }}>信息科学学院</span>
              </div>
            )}
          </div>

          <Menu
            mode="inline"
            selectedKeys={[selectedKey]}
            items={menuItems}
            className="sidebar-menu"
            style={{
              background: "transparent", borderRight: 0, marginTop: 8, color: "var(--color-sidebar-text)",
            }}
            theme="dark"
          />

          {/* 收起按钮 */}
          <div style={{
            position: "absolute", bottom: 16, width: "100%", textAlign: "center",
          }}>
            <Button
              type="text"
              icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
              onClick={() => setCollapsed(!collapsed)}
              style={{ color: "var(--color-sidebar-text)" }}
            />
          </div>
        </Sider>
      )}

      <Layout>
        {/* 移动端顶栏 */}
        {isMobile && (
          <div style={{
            height: 48, background: "var(--color-sidebar-bg)", display: "flex",
            alignItems: "center", padding: "0 12px", justifyContent: "space-between",
          }}>
            <Space>
              <Button type="text" icon={<MenuUnfoldOutlined />} aria-label="打开导航"
                onClick={() => setMobileMenuOpen(true)}
                style={{ color: "#fff" }} />
              <span style={{ color: "#fff", fontWeight: 600, fontSize: 15 }}>信科舆情研判台</span>
            </Space>
            {userName && (
              <Dropdown menu={{ items: [{ key: "logout", icon: <LogoutOutlined />, label: "退出", onClick: handleLogout }] }}>
                <Space style={{ cursor: "pointer" }}>
                  <UserOutlined style={{ color: "#94a3b8" }} />
                  <Text style={{ color: "#94a3b8", fontSize: 13 }}>{userName}</Text>
                </Space>
              </Dropdown>
            )}
          </div>
        )}

        {/* 桌面端顶栏 */}
        {!isMobile && (
          <div style={{
            height: 48, background: "var(--color-surface)", display: "flex",
            alignItems: "center", justifyContent: "space-between",
            padding: "0 24px", borderBottom: "1px solid var(--color-border)",
          }}>
            <Space>
              <Button type="text" icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                onClick={() => setCollapsed(!collapsed)} />
              <Text type="secondary" style={{ fontSize: 13 }}>
                {location.pathname === "/" && "仪表盘"}
                {location.pathname.startsWith("/events") && "事件中心"}
                {location.pathname.startsWith("/posts") && "帖子浏览"}
                {location.pathname === "/search" && "高级搜索"}
                {location.pathname === "/agent" && "AI 助手"}
                {location.pathname === "/alerts" && "告警中心"}
                {location.pathname === "/rules" && "监控规则"}
                {location.pathname === "/reports" && "报告中心"}
                {location.pathname === "/settings" && "设置"}
              </Text>
            </Space>
            {userName && (
              <Dropdown menu={{ items: [{ key: "logout", icon: <LogoutOutlined />, label: "退出", onClick: handleLogout }] }}>
                <Space style={{ cursor: "pointer" }}>
                  <div style={{
                    width: 28, height: 28, borderRadius: "50%", background: "var(--color-primary-bg)",
                    display: "flex", alignItems: "center", justifyContent: "center",
                    color: "var(--color-primary)", fontWeight: 600, fontSize: 13,
                  }}>
                    {userName[0]}
                  </div>
                  <Text style={{ fontSize: 13 }}>{userName}</Text>
                </Space>
              </Dropdown>
            )}
          </div>
        )}

        {/* 移动端弹出菜单 */}
        {isMobile && (
          <Drawer title="舆情研判台" placement="left" open={mobileMenuOpen}
            onClose={() => setMobileMenuOpen(false)}
            styles={{ body: { padding: 0, background: "var(--color-sidebar-bg)" } }}>
              <Menu mode="inline" selectedKeys={[selectedKey]} items={menuItems}
                style={{ background: "transparent", borderRight: 0 }}
                theme="dark" onClick={() => setMobileMenuOpen(false)} />
          </Drawer>
        )}

        <Content style={{
          padding: isMobile ? 12 : 24,
          overflow: "auto",
          maxWidth: 1440,
          margin: "0 auto",
          width: "100%",
        }}>
          {workspaceTabs.length > 0 && (
            <Tabs activeKey={routeKey === "/search" || routeKey === "/rules" ? routeKey : selectedKey}
              items={workspaceTabs} onChange={(key) => navigate(key)} />
          )}
          <Suspense fallback={<PageLoading />}>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/" element={<DashboardPage />} />
              <Route path="/events" element={<EventCenterPage />} />
              <Route path="/events/:id" element={<EventDetailPage />} />
              <Route path="/posts" element={<PostListPage />} />
              <Route path="/posts/:id" element={<PostDetailPage />} />
              <Route path="/search" element={<SearchPage />} />
              <Route path="/agent" element={<AgentChatPage />} />
              <Route path="/alerts" element={<AlertCenterPage />} />
              <Route path="/rules" element={<RulesPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Routes>
          </Suspense>
        </Content>
      </Layout>
    </Layout>
  );
}

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ConfigProvider
        locale={zhCN}
        theme={{
          token: {
            colorPrimary: "#087e8b",
            borderRadius: 6,
            fontFamily: "var(--font-sans)",
            colorBgContainer: "#ffffff",
            colorBorder: "#dbe4e8",
          },
        }}
      >
        <BrowserRouter>
          <AuthGuard>
            <AppLayout />
          </AuthGuard>
        </BrowserRouter>
      </ConfigProvider>
    </QueryClientProvider>
  );
}

export default App;
