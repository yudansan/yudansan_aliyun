# 部署与运维 TODO

以下为将 `yudansan_aliyun`（含外挂 `th_map` 数据监控看板）部署到云服务器并持续更新数据的后续操作清单。

## 1. 云服务器代码拉取与启动

- [ ] 确保云服务器同一父目录下存在 `yudansan_aliyun` 与 `th_map` 两个仓库（同级放置）：
  ```bash
  # 如尚未克隆 th_map，先在父目录执行：
  git clone https://github.com/yudansan/th_map.git
  # 如已存在则拉取最新代码：
  cd th_map && git pull && cd ..

  # 拉取或更新 yudansan_aliyun：
  cd yudansan_aliyun && git pull
  ```
- [ ] （首次部署推荐）检查或创建 `.env` 配置管理员初始密码与会话密钥：
  ```bash
  cat > .env << 'EOF'
  PORTAL_ADMIN_USER=admin
  PORTAL_ADMIN_PASSWORD=请改为你的强密码
  PORTAL_SECRET_KEY=请改为随机长字符串
  EOF
  ```
- [ ] 构建并后台启动容器：
  ```bash
  docker compose up -d --build
  ```
- [ ] 检查容器与健康状态：
  ```bash
  docker compose ps
  curl -fsS http://127.0.0.1/api/health
  ```

## 2. 上传 TH Map 数据文件（FTP / SFTP）

- [ ] 确认数据目录已自动创建：`yudansan_aliyun/data/th_map/`（对应容器内 `/app/data/th_map`）。
- [ ] 在本地生成最新数据后，通过 FTP / SFTP 将以下两个文件上传至 `yudansan_aliyun/data/th_map/`（**无需重启容器**）：
  - `servers.json`
  - `transfer_flows.json`
- [ ] （可选）配置本地定时同步脚本（如 `scp` / `sftp` / `rclone`），每日刷新后自动推送上述两个 JSON 文件。

## 3. 页面与后台配置验证

- [ ] 访问门户首页 `http://<服务器IP或域名>/`，确认「**数据监控看板**」卡片处于已启用状态并指向 `/th-map/`。
- [ ] 点击进入 `/th-map/` 与 `/th-map/transfers.html`，确认数据正常加载（未上传数据时应显示等待上传提示）。
- [ ] 登录管理后台 `/admin.html`：
  - [ ] 修改默认管理员密码（若首次使用默认密码启动）。
  - [ ] 在「站点设置」中核对 **TH Map 数据基地址（`thMapDataBaseUrl`）**，默认为 `/th-map/data`；如后续改用外部 CDN/OSS 地址，可在此直接修改保存。
  - [ ] 按需调整「数据监控看板」的可见性（`公开` 或 `仅登录可见`）。

## 4. 安全与生产环境加固（按需）

- [ ] 确认阿里云安全组与系统防火墙已放行 `80`（及 HTTPS 的 `443`）端口。
- [ ] 如需绑定域名与 HTTPS，参考 `nginx.conf` 配置宿主机 Nginx 反向代理 + `certbot` 证书，并将 `docker-compose.yml` 端口改为 `127.0.0.1:8000:80`。
- [ ] 定期备份 `yudansan_aliyun/data/portal.db`。
