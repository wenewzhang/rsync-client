# rsync-client (Debian)

带 WebUI 的 rsync 同步客户端，用于定时从 **rsync-server**（或其它 rsync 服务端）同步数据到本地目录。

功能：

- 首次访问 WebUI 设置管理员用户名与密码（加盐 PBKDF2 哈希，保存在 `/data/admin.json`）
- 登录后管理同步任务：新建 / 编辑 / 删除 / 启用停用 / 立即同步
- 每个任务可配置 Cron 定时计划，由内置调度器自动执行
- 每次同步的命令与输出写入日志文件，可在 WebUI 在线查看 / 清空
- 支持 rsync daemon（`rsync://`）与 rsync over SSH 两种模式

## 快速开始

```bash
docker compose up -d --build
```

浏览器打开 `http://<主机>:8081`。首次访问会进入“首次设置”页面，创建管理员账号后即登录；
之后访问需使用管理员用户名 / 密码登录。登录后可点击“新建任务”添加同步任务。

端口与数据目录在 `docker-compose.yml` 中定义：

```yaml
ports:
  - "8081:5000"
volumes:
  - ./data:/data
```

## 目录结构

```
.
├── Dockerfile
├── docker-compose.yml
├── entrypoint.sh
├── requirements.txt
├── app/
│   ├── app.py          # Flask 路由与登录保护
│   ├── auth.py         # 管理员账号（PBKDF2 加盐哈希）
│   ├── db.py           # SQLite 任务存储
│   ├── rsync.py        # 执行 rsync、写日志、记录状态
│   ├── scheduler.py    # APScheduler 定时调度
│   ├── templates/      # WebUI 页面
│   └── static/         # 样式
└── data/               # 持久化数据（勿提交）
    ├── admin.json      # 管理员账号
    ├── tasks.db        # 任务数据库
    ├── logs/           # 同步日志 task-<id>.log
    ├── secrets/        # 临时 rsync 密码文件
    └── sync/           # 默认本地保存目录
```

## 配置

| 变量 | 说明 | 默认 |
| --- | --- | --- |
| `DATA_DIR` | 容器内数据目录（挂载到宿主机 `./data`） | `/data` |
| `SECRET_KEY` | Flask 会话签名密钥，生产环境务必修改 | `rsync-client-secret` |
| `TZ` | 定时任务使用的时区 | `Asia/Shanghai` |

> 修改 `SECRET_KEY` 会使现有登录会话失效，需要重新登录（管理员账号不受影响）。

## 同步 rsync-server 的数据

### 方式一：rsync daemon（默认，推荐）

在 rsync-server 的 WebUI 中设置好 rsync 访问用户名 / 密码（默认模块 `shared`，默认端口 `873`），
然后在客户端新建任务：

- **同步模式**：Rsync Daemon
- **远程主机**：rsync-server 的地址
- **端口**：`873`
- **模块名**：`shared`（或与服务端一致）
- **用户名 / 密码**：与 rsync-server WebUI 中设置的访问凭据一致
- **本地保存目录**：例如 `/data/sync/shared`（对应宿主机的 `./data/sync/shared`）

保存后可点击“立即同步”测试，或填写 Cron 表达式定时执行。示例命令（自动生成）：

```bash
rsync -a --compress --port=873 --password-file=/data/secrets/task-1.pass \
  rsyncuser@192.168.1.10::shared /data/sync/shared
```

### 方式二：rsync over SSH

如果 rsync-server 通过 SSH（默认 2222 端口）访问，并使用生成的 ed25519 证书：

1. 从 rsync-server WebUI 下载私钥（`.key`），放到客户端挂载目录，例如 `./data/sync/keys/id_ed25519`（权限 600）。
2. 新建任务，同步模式选 **SSH**，填写主机、远程路径（如 `/data/`）、用户名。
3. 在“额外 rsync 参数”中指定私钥与端口，例如：

```
-e "ssh -p 2222 -i /data/sync/keys/id_ed25519 -o StrictHostKeyChecking=no"
```

## Cron 定时计划

使用 5 段 crontab 格式（分 时 日 月 星期），留空表示仅手动执行：

| 表达式 | 含义 |
| --- | --- |
| `*/5 * * * *` | 每 5 分钟 |
| `0 2 * * *` | 每天 02:00 |
| `0 */6 * * *` | 每 6 小时 |
| `0 3 * * 1` | 每周一 03:00 |

任务列表中会显示下一次运行时间。

## 同步日志

每次执行都会把命令、rsync 输出、退出码与结果状态追加到
`/data/logs/task-<任务ID>.log`。在任务列表点击“日志”即可在 WebUI 查看，也可清空日志。
任务列表中的状态徽章显示最近一次的执行结果（成功 / 失败 / 运行中 / 未运行）。

## 故障排查

### `@ERROR: auth failed on module ...`（退出码 5）

表示服务端拒绝了认证，客户端命令本身没有问题。按以下顺序检查：

1. 打开 rsync-server 的 WebUI（`http://<服务端>:8888`），查看 **rsync 访问凭据** 中的用户名和密码。
   客户端任务的“用户名 / 密码 (Daemon)”必须与之完全一致（默认是 `rsyncuser` / `changeit`）。
2. “密码”一栏只填**密码本身**，不要填 `user:password` 格式。
3. 如果刚在 rsync-server WebUI 中修改过**用户名**，需要重启 rsync-server 容器，让 rsyncd 重新加载
   `auth users`；只改密码则立即生效。
4. 可在客户端容器内手动验证：

   ```bash
   echo '服务端密码' > /tmp/p && chmod 600 /tmp/p
   rsync -av --port=873 --password-file=/tmp/p \
     rsyncuser@<服务端IP>::photos /tmp/test/
   ```

## 手动运行（不使用 compose）

```bash
docker build -t rsync-client:latest .
docker run -d --name rsync-client \
  -p 8081:5000 \
  -e SECRET_KEY=change-me-in-production \
  -v "$PWD/data:/data" \
  rsync-client:latest
```
