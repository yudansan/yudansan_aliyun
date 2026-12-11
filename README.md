# Cloud Portal · 外部访问欢迎入口

轻量级浅色极简门户，内置 **FastAPI + SQLite 账号与模块管理系统**，适合作为云服务器外部访问的统一欢迎页与服务导航入口。

## 核心能力

- **公开欢迎页 + 登录门禁控制**：访客可浏览欢迎页与「公开可见」模块；登录后可解锁「仅登录后可见」模块。
- **在线管理后台（`/admin.html`）**：
  - **模块管理**：在线新增、编辑、删除、启用/停用入口模块，控制公开或仅登录可见，无需手动改服务器文件。
  - **账号管理**：仅管理员可创建/分配账号（关闭公开注册），支持启用/禁用、角色切换（管理员 / 普通成员）、重置密码与删除。
  - **站点设置**：在线修改页面标题、品牌名、主副标题与页脚文案。
  - **修改密码**：所有已登录用户均可在后台修改自己的密码。
- **数据持久化**：SQLite 数据库（`data/portal.db`）与会话密钥（`data/.secret_key`）均保存在 `data/` 目录，容器重建不丢数据。

## 目录结构

```
portal/
├─ index.html           # 门户欢迎页
├─ admin.html           # 在线管理后台
├─ config.json          # 首次启动时的默认种子配置
├─ assets/
│  ├─ style.css         # 浅色极简主题样式
│  ├─ app.js            # 门户渲染与登录弹窗交互
│  └─ admin.js          # 管理后台逻辑
├─ server/
│  ├─ app.py            # FastAPI 主程序（页面 + 鉴权 + 管理 API）
│  ├─ auth.py           # PBKDF2 密码哈希与 HMAC 会话 Cookie
│  └─ db.py             # SQLite 初始化与种子数据导入
├─ requirements.txt
├─ Dockerfile
├─ docker-compose.yml
└─ nginx.conf           # 宿主机 Nginx 反向代理参考配置
```

## 云服务器部署与升级

### 1. Docker Compose 一键部署（推荐）

```bash
git pull
# 建议先设置环境变量或 .env 中的 PORTAL_ADMIN_PASSWORD
docker compose up -d --build
```

> **提示**：如果你之前使用纯静态 Nginx 容器占用着 `80` 端口，升级前请先停止旧容器：`docker rm -f cloud-portal`，再执行 `docker compose up -d --build`。

### 2. 默认管理员账号

首次启动且数据库为空时，系统会自动创建管理员账号：
- 用户名：`admin`（可通过环境变量 `PORTAL_ADMIN_USER` 修改）
- 初始密码：`Admin@123456`（可通过环境变量 `PORTAL_ADMIN_PASSWORD` 修改）

**首次登录后请立即在管理后台的「修改密码」页面更改初始密码。**

### 3. 本地开发调试

```bash
pip install -r requirements.txt
uvicorn server.app:app --reload --port 8000
```
