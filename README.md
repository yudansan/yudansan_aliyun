# Cloud Portal · 外部访问欢迎入口

轻量级浅色极简静态门户，作为云服务器外部访问的统一欢迎页与服务导航入口。

## 目录结构

```
portal/
├─ index.html        # 欢迎页骨架
├─ config.json       # 站点文案与接入模块配置（免改 HTML 直接扩展）
├─ assets/
│  ├─ style.css      # 浅色极简主题样式
│  └─ app.js         # 配置加载、模块渲染与弹窗交互
├─ nginx.conf        # Nginx 站点配置（含子路径反向代理示例）
└─ Dockerfile        # 容器化部署镜像定义
```

## 接入新模块

编辑 `config.json` 中的 `modules` 数组：

- **启用已有槽位**：填入 `url`（如 `/th-map/` 或 `https://...`），并将 `status` 改为 `"active"`、`tag` 改为 `"已启用"`。
- **新增槽位**：在 `modules` 中追加对象即可，页面会自动渲染并更新计数。

## 云服务器部署方式

### 方式一：Docker 一键运行

```bash
docker build -t cloud-portal .
docker run -d --name cloud-portal -p 80:80 --restart unless-stopped cloud-portal
```

如需热更新 `config.json`，可将其挂载为卷：

```bash
docker run -d --name cloud-portal -p 80:80 \
  -v $(pwd)/config.json:/usr/share/nginx/html/config.json:ro \
  --restart unless-stopped cloud-portal
```

### 方式二：Nginx 直接托管

1. 将 `index.html`、`config.json`、`assets/` 复制到 `/usr/share/nginx/html/`（或自定义站点目录）。
2. 参考 `nginx.conf` 配置虚拟主机并执行 `nginx -t && systemctl reload nginx`。
3. 如需对外开放 HTTPS，建议配合 Certbot / Caddy 或云厂商负载均衡配置 TLS 证书；若后续接入内部看板，建议在 Nginx 层增加 Basic Auth 或 SSO 鉴权。
