# rsync-client (Debian)

带 WebUI 的 rsync 同步客户端，用于定时从 **rsync-server**（或其它 rsync 服务端）同步数据到本地目录。

功能：

- 首次访问 WebUI 设置管理员用户名与密码（加盐 PBKDF2 哈希，保存在 `/data/admin.json`）
- 登录后管理同步任务：新建 / 编辑 / 删除 / 启用停用 / 立即同步
- 每个任务可配置 Cron 定时计划，由内置调度器自动执行
- 每次同步的命令与输出写入日志文件，可在 WebUI 在线查看 / 清空
- 支持 rsync daemon（`rsync://`）与 rsync over SSH 两种模式
- SSH 模式任务可在 WebUI 中选择认证方式：输入密码，或选择已保存的 SSH 私钥
- 可在 WebUI 中保存 SSH 私钥（0600 权限），选择密钥认证时自动带上 `-i` 与端口参数
- WebUI 支持中文 / 英文切换（右上角“中文 / English”按钮，选择保存在浏览器会话及 `data/lang.json` 中，重启后保留）

## 快速开始

```bash
docker compose up -d --build
```

浏览器打开 `http://<主机>:8081`。首次访问会进入“首次设置”页面，创建管理员账号后即登录；
之后访问需使用管理员用户名 / 密码登录。登录后可点击“新建任务”添加同步任务。

在 威联通（QNAP）Onenas 的 Container Manager 中创建容器的示例（容器名称、端口与数据目录按实际情况填写）：

![在 Onenas 中创建 rsync-client 容器](https://raw.githubusercontent.com/wenewzhang/rsync-client/main/images/create-rsync-client-docker-on-onenas.webp)

任务列表页：可查看每个任务的最近执行状态、下次运行时间，以及“立即同步 / 日志 / 编辑 / 删除”等操作：

![rsync-client 任务列表](https://raw.githubusercontent.com/wenewzhang/rsync-client/main/images/rsync-client-tasks.webp)

任务设置页：配置同步模式（Daemon / SSH）、远程地址、认证方式与 Cron 定时计划：

![rsync-client 任务设置](https://raw.githubusercontent.com/wenewzhang/rsync-client/main/images/rsync-client-setting.webp)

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
    ├── lang.json       # WebUI 语言偏好（zh / en）
    ├── tasks.db        # 任务数据库
    ├── logs/           # 同步日志 task-<id>.log
    ├── secrets/        # 临时 rsync 密码文件
    ├── ssh/            # WebUI 保存的 SSH 私钥
    │   ├── keys.json   # 密钥名称/指纹索引（不含私钥内容）
    │   └── keys/       # 私钥文件，权限 0600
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

SSH 模式下可在任务表单中选择**认证方式**：输入密码，或使用已保存的私钥。

私钥可以直接在 WebUI 中保存，无需再手动复制密钥文件到挂载目录：

1. 从 rsync-server WebUI 下载私钥（`.key` 文件）。
2. 在客户端 WebUI 顶部导航进入 **SSH 密钥** → 填写名称并粘贴完整私钥文本 → 保存。
   私钥以 0600 权限写入 `/data/ssh/keys/`，页面只显示名称和指纹，不会再次回显私钥内容。
   定时同步请使用**无口令（passphrase）**的私钥，否则 SSH 会等待交互输入导致任务失败。
3. 新建任务，同步模式选 **SSH**，填写远程主机、用户名、远程路径（如 `/data/`）和 **SSH 端口**
   （rsync-server 默认为 `2222`，普通 SSH 为 `22`），然后在“认证方式”中选择：
   - **选择已保存的密钥**：在 **SSH 私钥** 中选择刚保存的密钥；留空则使用 ssh 默认密钥。
   - **输入密码**：在密码框中填写 SSH 登录密码。镜像已安装 `sshpass`，密码通过 `SSHPASS` 环境变量传递，
     不会出现在命令行或日志中；服务端需允许密码登录。
4. 保存后无需在“额外 rsync 参数”中手写 `-e`，客户端会自动生成类似下面的命令。

密钥认证：

```bash
rsync -a --compress --timeout=3600 \
  -e "ssh -o BatchMode=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -p 2222 -i /data/ssh/keys/<密钥文件>" \
  user@192.168.1.10:/data/ /data/sync/shared
```

密码认证：

```bash
rsync -a --compress --timeout=3600 \
  -e "sshpass -e ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PreferredAuthentications=password -o PubkeyAuthentication=no -o NumberOfPasswordPrompts=1 -p 2222" \
  user@192.168.1.10:/data/ /data/sync/shared
```

> SSH 模式下，“额外 rsync 参数”中的 `-e` / `--rsh` 会被自动忽略，避免与上述配置冲突；
> 端口请在任务的“SSH 端口”字段中填写（Daemon 模式下该字段仍用于 rsync 的 `--port`）。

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
