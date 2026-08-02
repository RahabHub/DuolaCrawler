/**
 * 应用入口 — 响应式布局 + 认证守卫。
 * Author: Rahab
 */

import { useState, useEffect, Suspense, lazy } from "react";
import { BrowserRouter, Routes, Route, NavLink, useLocation, useNavigate } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ConfigProvider, Layout, Menu, Button, Grid, Dropdown, Space, Typography } from "antd";
import {
  DashboardOutlined, UnorderedListOutlined, RobotOutlined,
  AlertOutlined, MenuFoldOutlined, MenuUnfoldOutlined, LogoutOutlined,
  UserOutlined, SettingOutlined, FileTextOutlined, SearchOutlined, BellOutlined,
} from "@ant-design/icons";
import zhCN from "antd/locale/zh_CN";
import DashboardPage from "./pages/DashboardPage";
import PostListPage from "./pages/PostListPage";
import PostDetailPage from "./pages/PostDetailPage";
import AgentChatPage from "./pages/AgentChatPage";
import AlertCenterPage from "./pages/AlertCenterPage";
import SettingsPage from "./pages/SettingsPage";
import ReportsPage from "./pages/ReportsPage";
import SearchPage from "./pages/SearchPage";
import RulesPage from "./pages/RulesPage";
import LoginPage from "./pages/LoginPage";
import PageLoading from "./components/PageLoading";
import { isLoggedIn, clearToken, fetchMe } from "./api/client";

const queryClient = new QueryClient();
const { Sider, Content, Header } = Layout;
const { useBreakpoint } = Grid;
const { Text } = Typography;

/** 认证守卫: 未登录重定向到 /login */
function AuthGuard({ children }: { children: React.ReactNode }) {
  const location = useLocation();
  if (!isLoggedIn() && location.pathname !== "/login") {
    return <LoginPage />;
  }
  if (isLoggedIn() && location.pathname === "/login") {
    window.location.href = "/";
    return null;
  }
  return <>{children}</>;
}

function AppLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const screens = useBreakpoint();
  const location = useLocation();
  const navigate = useNavigate();
  const isMobile = !screens.md;
  const [userName, setUserName] = useState("");

  useEffect(() => {
    if (isLoggedIn()) {
      fetchMe().then(u => setUserName(u.nickname || "用户")).catch(() => {});
    }
  }, []);

  const handleLogout = () => {
    clearToken();
    queryClient.clear();
    navigate("/login");
  };

  const menuItems = [
    { key: "/", icon: <DashboardOutlined />, label: <NavLink to="/">仪表盘</NavLink> },
    { key: "/posts", icon: <UnorderedListOutlined />, label: <NavLink to="/posts">帖子浏览</NavLink> },
    { key: "/agent", icon: <RobotOutlined />, label: <NavLink to="/agent">AI 助手</NavLink> },
    { key: "/alerts", icon: <AlertOutlined />, label: <NavLink to="/alerts">告警中心</NavLink> },
    { key: "/settings", icon: <SettingOutlined />, label: <NavLink to="/settings">设置</NavLink> },
    { key: "/reports", icon: <FileTextOutlined />, label: <NavLink to="/reports">报告</NavLink> },
    { key: "/search", icon: <SearchOutlined />, label: <NavLink to="/search">搜索</NavLink> },
    { key: "/rules", icon: <BellOutlined />, label: <NavLink to="/rules">规则</NavLink> },
  ];

  const selectedKey = "/" + location.pathname.split("/")[1];

  return (
    <Layout style={{ minHeight: "100vh" }}>
      {!isMobile && (
        <Sider collapsible collapsed={collapsed} onCollapse={setCollapsed} theme="light" width={200}
          style={{ borderRight: "1px solid #f0f0f0" }}>
          <div style={{ height: 56, display: "flex", alignItems: "center", justifyContent: "center",
            fontWeight: "bold", fontSize: collapsed ? 14 : 16, borderBottom: "1px solid #f0f0f0", color: "#1677ff" }}>
            {collapsed ? "舆情" : "哆啦舆情"}
          </div>
          <Menu mode="inline" selectedKeys={[selectedKey]} items={menuItems} style={{ borderRight: 0, marginTop: 8 }} />
        </Sider>
      )}

      <Layout>
        {/* 顶部栏 */}
        {(isMobile || !isMobile) && (
          <Header style={{ background: "#fff", padding: "0 16px", display: "flex",
            alignItems: "center", justifyContent: "space-between", borderBottom: "1px solid #f0f0f0", height: 48 }}>
            <Space>
              {isMobile && (
                <Button type="text" icon={collapsed ? <MenuUnfoldOutlined /> : <MenuFoldOutlined />}
                  onClick={() => setCollapsed(!collapsed)} />
              )}
              <span style={{ fontWeight: "bold", fontSize: 16, color: "#1677ff" }}>哆啦舆情</span>
            </Space>
            {userName && (
              <Dropdown menu={{ items: [{ key: "logout", icon: <LogoutOutlined />, label: "退出登录", onClick: handleLogout }] }}>
                <Space style={{ cursor: "pointer" }}>
                  <UserOutlined />
                  <Text>{userName}</Text>
                </Space>
              </Dropdown>
            )}
          </Header>
        )}

        {/* 移动端菜单 */}
        {isMobile && collapsed && (
          <div style={{ position: "fixed", top: 48, left: 0, right: 0, bottom: 0, background: "rgba(0,0,0,0.3)", zIndex: 100 }}
            onClick={() => setCollapsed(false)}>
            <div style={{ background: "#fff", width: 200, height: "100%", paddingTop: 8 }}
              onClick={(e) => e.stopPropagation()}>
              <Menu mode="inline" selectedKeys={[selectedKey]} items={menuItems} style={{ borderRight: 0 }}
                onClick={() => setCollapsed(false)} />
            </div>
          </div>
        )}

        <Content style={{ padding: isMobile ? 12 : 24, background: "#f5f5f5", overflow: "auto",
          maxWidth: 1400, margin: "0 auto", width: "100%" }}>
          <Suspense fallback={<PageLoading />}>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/" element={<DashboardPage />} />
            <Route path="/posts" element={<PostListPage />} />
            <Route path="/posts/:id" element={<PostDetailPage />} />
            <Route path="/agent" element={<AgentChatPage />} />
            <Route path="/alerts" element={<AlertCenterPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/search" element={<SearchPage />} />
            <Route path="/rules" element={<RulesPage />} />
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
      <ConfigProvider locale={zhCN} theme={{ token: { colorPrimary: "#1677ff", borderRadius: 6 } }}>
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
