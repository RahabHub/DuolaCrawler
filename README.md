# 哆啦校圈舆情研判平台

面向北京语言大学信息科学学院的低值守舆情监测系统。平台持续观察全校公开信息，优先识别、归并和呈现与信息科学学院相关的事件，减少日常值守和重复研判工作。

## 主要能力

- **增量采集**：采集帖子、话题、评论和热榜快照，更新既有帖子的互动数据。
- **历史评论回访**：发现评论数增长时立即补采，并按帖子年龄、学院相关性、风险和热度轮转复查历史帖子。
- **智能分析**：使用 DeepSeek 兼容接口完成情感识别、风险分类和摘要生成。
- **事件归并**：将关联帖子聚合为事件，计算热度、突发度、争议度、学院关联度和参与规模。
- **过程梳理**：保存事件指标快照和关键节点，以曲线、时间线、传播路径及证据引用展示事件演变。
- **低频告警**：按事件合并重复信号，支持风险升级通知、静默时段、自动结束和人工处置状态。
- **AI 助手**：支持事件上下文、连续对话和可追溯引用，回答与原帖和事件证据关联。
- **舆情通报**：自动生成日报、周报和月报，记录逐收件人投递状态并重试失败任务。
- **低值守运维**：提供采集健康状态、Redis 熔断、任务互斥、数据库自动迁移和校验备份。
- **权限管理**：支持管理员、分析员和只读用户；登录凭证仅保存摘要，浏览器使用 HttpOnly Cookie。

## 技术架构

```text
浏览器
  │
  ▼
Nginx ── 静态前端（React）
  │
  ├── /api/ ─────┐
  └── /static/ ──┤
                  ▼
             FastAPI API ───── MySQL
                  │
                  ▼
                Redis
                  ▲
                  │
        Celery Worker ◄── Celery Beat
          采集 / 分析       周期调度
          告警 / 报告       备份 / 重试
```

API、Celery Worker 和 Celery Beat 是三个独立进程。只启动 API 可以访问页面和接口，但不会自动执行采集、报告或备份任务。

| 层级 | 技术 |
| --- | --- |
| 后端 | Python 3.12+、FastAPI、SQLAlchemy 2、Alembic |
| 数据库与队列 | MySQL 8、Redis、Celery |
| AI | DeepSeek API（OpenAI 兼容客户端） |
| 前端 | React 19、TypeScript 6、Ant Design 6、ECharts 6、Vite 8 |
| 报告 | python-docx、Markdown；可选 LibreOffice PDF 转换 |

## 目录结构

```text
duola/
├── backend/
│   ├── alembic/             # 数据库迁移
│   ├── app/
│   │   ├── api/routes/      # HTTP API
│   │   ├── models/          # SQLAlchemy 模型
│   │   ├── services/        # 采集、分析、告警、报告和备份
│   │   ├── tasks/           # Celery 任务与调度
│   │   └── main.py          # FastAPI 入口
│   ├── tests/
│   ├── manage.py            # 备份、校验和恢复命令
│   └── requirements.txt
├── frontend/
│   ├── src/
│   ├── tests/
│   └── package.json
├── .gitignore
└── README.md
```

## 环境要求

- Python 3.12+
- Node.js 22.12+（推荐 Node.js 22 LTS）
- MySQL 8.0+
- Redis 6+
- Linux 生产环境建议使用 Nginx 和 systemd

## 本地运行

### 1. 获取代码

```bash
git clone https://github.com/RahabHub/DuolaCrawler.git
cd DuolaCrawler
```

### 2. 创建数据库

以下示例仅授予应用账号管理 `duola` 数据库的权限，请替换密码：

```sql
CREATE DATABASE duola
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER 'duola_admin'@'127.0.0.1'
  IDENTIFIED BY 'replace-with-a-strong-password';

GRANT ALL PRIVILEGES ON duola.*
  TO 'duola_admin'@'127.0.0.1';
```

### 3. 安装后端

```bash
cd backend
python -m venv .venv
```

Linux：

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

Windows PowerShell：

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

复制环境变量模板：

```bash
cp .env.example .env
```

Windows PowerShell 使用：

```powershell
Copy-Item .env.example .env
```

至少配置以下内容：

```ini
DATABASE_HOST=127.0.0.1
DATABASE_PORT=3306
DATABASE_NAME=duola
DATABASE_USER=duola_admin
DATABASE_PASSWORD=replace-with-a-strong-password

REDIS_HOST=127.0.0.1
REDIS_PORT=6379
REDIS_DB=0
CELERY_RESULT_DB=1

DEEPSEEK_API_KEY=sk-replace-me

FRONTEND_BASE_URL=http://localhost:5173
AUTH_COOKIE_SECURE=false
```

SMTP、模型、备份目录和采集周期等配置见 [`backend/.env.example`](backend/.env.example)。`.env` 包含密码和密钥，禁止提交到 Git。

### 4. 启动后端服务

分别打开三个终端，并确保都已进入后端虚拟环境。

API：

```bash
python -m uvicorn app.main:app --host 127.0.0.1 --port 18080
```

Worker（Linux）：

```bash
python -m celery -A app.tasks.celery_app:celery_app worker --loglevel=INFO --concurrency=1
```

Worker（Windows）：

```powershell
python -m celery -A app.tasks.celery_app:celery_app worker --loglevel=INFO --pool=solo
```

Beat：

```bash
python -m celery -A app.tasks.celery_app:celery_app beat --loglevel=INFO
```

API 启动时会自动执行 Alembic 迁移并写入必要的种子数据。也可以手动迁移：

```bash
python -m alembic upgrade head
```

### 5. 保存初始管理员 Token

系统仅在首次创建管理员时输出一次完整 Token，数据库只保存不可逆摘要。请立即保存；后续无法从数据库还原明文。

前台启动时从 API 控制台查看。使用 systemd 时可从首次启动日志查看，例如：

```bash
journalctl -u duola-api.service -n 100 --no-pager
```

管理员以后创建用户时，新 Token 同样只返回一次。

### 6. 启动前端

```bash
cd ../frontend
npm ci
```

本地 API 使用 18080 端口时，新建 `.env.local`：

```ini
VITE_API_BASE_URL=http://localhost:18080
```

启动开发服务器：

```bash
npm run dev
```

浏览器打开 `http://localhost:5173`，使用初始管理员 Token 登录。

## 周期任务

Celery Beat 默认使用 `Asia/Shanghai` 时区：

| 任务 | 默认计划 |
| --- | --- |
| 完整监测流水线 | 每 5 分钟，可通过 `CRAWL_INTERVAL_MINUTES` 调整 |
| 数据库备份 | 每天 03:30 |
| 每日简报 | 每天 08:15 |
| 报告失败投递重试 | 每 30 分钟 |
| 周报 | 每周一 08:00 |
| 月报 | 每月 1 日 08:00 |

监测任务使用 Redis 锁避免重复执行；连续失败时会自动熔断并延迟重试。

## 生产部署要点

生产环境应分别托管 API、Worker 和 Beat，并让 Nginx 提供前端文件和同源反向代理。API 可使用任意未占用的本机高端口，例如 `18080`。

后端关键配置：

```ini
FRONTEND_BASE_URL=https://your-domain.example
AUTH_COOKIE_SECURE=true
BACKUP_DIR=/var/backups/duola
```

API 启动示例：

```bash
python -s -m uvicorn app.main:app \
  --host 127.0.0.1 \
  --port 18080 \
  --workers 1 \
  --proxy-headers \
  --forwarded-allow-ips=127.0.0.1
```

前端生产配置已使用同源 API。构建时执行：

```bash
cd frontend
npm ci
npm run build
```

将 `dist/` **内部的文件**部署到站点根目录，不要额外嵌套一层 `dist`。

Nginx 核心配置示例：

```nginx
server {
    listen 80;
    server_name your-domain.example;
    root /var/www/duola;
    index index.html;

    location / {
        try_files $uri $uri/ /index.html;
    }

    location /api/ {
        proxy_pass http://127.0.0.1:18080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location /static/ {
        proxy_pass http://127.0.0.1:18080;
        proxy_set_header Host $host;
    }
}
```

正式使用时应配置 HTTPS，并将 80 端口跳转到 443。

## 备份与恢复

立即生成并校验数据库备份：

```bash
cd backend
python manage.py backup
```

检查最近备份：

```bash
python manage.py check-backup
```

恢复操作要求显式输入目标数据库名，执行前请确认文件和目标环境：

```bash
python manage.py restore /path/to/backup.sql.gz --confirm duola
```

## 测试

后端：

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest
```

前端：

```bash
cd frontend
npm ci
npm test
npm run lint
npm run build
```

## 数据与安全

- 不要提交 `.env`、Token、数据库文件、备份、抓包文件、报告或本地图片。
- 管理员 Token 与新用户 Token 只展示一次，应使用密码管理器妥善保存。
- 数据默认长期保存；帖子删除采用软删除，可由管理员恢复。
- 采集和处理数据前，应确认已获得必要授权，并遵守数据来源平台规则、隐私要求和适用法律。
- 建议仅在可信网络中开放 MySQL 和 Redis，公网只暴露 Nginx 的 HTTP/HTTPS 端口。

## 许可

[MIT License](LICENSE)
