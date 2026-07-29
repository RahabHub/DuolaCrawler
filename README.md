# 哆啦校圈舆情监测系统

针对微信小程序"哆啦校圈"的校园舆情监测平台。支持自动爬取、AI 情感分析、风险告警、周报月报自动生成。

## 功能概览

- **自动爬取** — 定时采集帖子、评论、热榜，白天约5分钟/次，夜间约30分钟/次，带随机抖动
- **AI 分析** — 接入 DeepSeek API，对帖子进行情感分类和风险检测（人身安全、学院投诉、心理健康、诈骗、谣言等）
- **实时告警** — 关键词 + LLM 双重检测，严重告警自动邮件通知
- **AI 助手** — 自然语言交互，可搜索帖子、梳理事件脉络、分析各方观点
- **周报/月报** — 每周一、每月1日自动生成 Word 报告，含数据概览、情感趋势、风险汇总、AI 综合分析
- **用户管理** — Token 凭证体系，管理员可生成分发登录凭证，用户自行填写邮箱接收告警

## 技术栈

| 层级 | 技术 |
|------|------|
| 后端框架 | Python 3.13 + FastAPI |
| 数据库 | MySQL 8.0 |
| 任务调度 | APScheduler |
| AI/LLM | DeepSeek API (兼容 OpenAI SDK) |
| 邮件 | SMTP (网易 163 / QQ 邮箱) |
| 前端 | React 19 + TypeScript + Ant Design 5 + ECharts |
| 分词 | jieba |

## 项目结构

```
DuolaCrawler/
├── backend/
│   ├── app/
│   │   ├── api/routes/     # FastAPI 路由 (帖子/仪表盘/告警/Agent/报告/用户)
│   │   ├── models/         # SQLAlchemy ORM 模型
│   │   ├── services/       # 业务逻辑 (爬虫/情感分析/告警引擎/邮件/报告/AI Agent)
│   │   ├── utils/          # 工具 (AES解密/信科院关键词/审计日志)
│   │   ├── config.py       # 配置管理
│   │   ├── database.py     # 数据库连接
│   │   └── main.py         # FastAPI 入口 + 定时任务调度
│   ├── requirements.txt
│   └── .env.example        # 环境变量模板
├── frontend/
│   ├── src/
│   │   ├── api/            # API 客户端
│   │   ├── pages/          # 页面组件
│   │   ├── components/     # 通用组件
│   │   ├── App.tsx         # 路由 + 布局
│   │   └── main.tsx        # 入口
│   └── package.json
├── .gitignore
├── LICENSE
└── README.md
```

## 部署指南

### 环境要求

- Python 3.12+
- Node.js 20+
- MySQL 8.0

### 1. 克隆仓库

```bash
git clone https://github.com/RahabHub/DuolaCrawler.git
cd DuolaCrawler
```

### 2. 后端配置

**创建 Python 虚拟环境并安装依赖：**

```bash
cd backend
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**配置环境变量：**

复制 `.env.example` 为 `.env`，填写以下内容：

```ini
# MySQL 数据库
DATABASE_HOST=localhost
DATABASE_PORT=3306
DATABASE_NAME=duola
DATABASE_USER=your_user
DATABASE_PASSWORD=your_password

# DeepSeek API (从 platform.deepseek.com 获取)
API_KEY=sk-your-key-here

# 邮件发送 (告警通知用)
MAIL_SEND_HOST=smtp.163.com
MAIL_PORT=465
MAIL_USERNAME=your_email@163.com
MAIL_PASSWORD=your_smtp_password
```

> 邮件服务支持 163 邮箱和 QQ 邮箱的 SMTP。使用 163 邮箱需要在设置中开启 SMTP 服务并获取授权码。

**创建数据库：**

```sql
CREATE DATABASE duola CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```

数据库表会在后端首次启动时自动创建，无需手动执行 SQL。

**启动后端：**

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

首次启动时会自动：
- 创建所有数据库表
- 预置默认告警规则
- 创建管理员账号（Token 打印在控制台，请妥善保管）
- 立即执行一次数据采集

### 3. 前端配置

```bash
cd frontend
npm install
npm run dev
```

前端开发服务器默认运行在 `http://localhost:5173`。

### 4. 首次使用

1. 浏览器打开 `http://localhost:5173`
2. 输入控制台打印的管理员 Token 登录
3. 进入「设置」页面，填写邮箱地址（用于接收告警）
4. 如需添加其他用户，在「设置」→「用户管理」中生成新 Token 分发

### 5. 生产环境部署

**后端 (Linux + systemd)：**

创建 `/etc/systemd/system/duola.service`：

```ini
[Unit]
Description=Duola Crawler
After=network.target

[Service]
Type=simple
User=www
WorkingDirectory=/opt/DuolaCrawler/backend
ExecStart=/opt/DuolaCrawler/backend/venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable duola --now
```

**前端 (Nginx)：**

```bash
cd frontend
npm run build
cp -r dist /var/www/duola/
```

Nginx 配置示例：

```nginx
server {
    listen 80;
    server_name your-domain.com;

    location / {
        root /var/www/duola;
        try_files $uri /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /static/ {
        proxy_pass http://127.0.0.1:8000;
    }
}
```

## 数据采集说明

系统采集哆啦校圈微信小程序中全校所有帖子。通过关键词自动标记信息科学学院相关的内容。

**小程序逆向方法：**

1. 使用微信 PC 版打开目标小程序，Charles 抓包获取 `.har` 文件
2. 分析 HAR 提取 API 接口和认证方式
3. 定位小程序 wxapkg 文件路径：`%APPDATA%/Tencent/xwechat/radium/users/.../applet/packages/<appid>/<version>/__APP__.wxapkg`
4. 使用 `pc_wxapkg_decrypt.exe`（npm 包 `mp-wxapkg-unpacker` 自带）解密 V1MMWX 格式
5. 解包后在 `app-service.js` 中搜索 AES 密钥

**所有读操作无需登录**，帖子列表、详情、评论均可直接访问。如需发帖或点赞才需要微信登录态。

## 许可

MIT License — 可自由使用、修改、分发，无额外限制。
