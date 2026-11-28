# GAWorld 服务器部署与自动部署 CLI

> **类型**：运维 ｜ **状态**：✅ 可用 ｜ **更新**：2026-11-04 ｜ [文档索引](../README.md)

本文档描述当前两个服务的服务器运行方式：

```text
Dashboard / Team Board: 8766
Agent Relay:            8877
```

## 一次性部署

在服务器仓库目录执行：

```bash
python scripts/deploy_services.py deploy \
  --repo "$HOME/GAWorld" \
  --branch Dev \
  --process-manager systemd-user \
  --host 0.0.0.0 \
  --dashboard-port 8766 \
  --relay-port 8877
```

如果要先部署本次集成分支，把 `--branch Dev` 改成：

```bash
--branch integration/latest-dev-2026-09-04
```

该命令会执行：

```text
git fetch origin
git switch <branch>
git pull --ff-only origin <branch>
创建或复用 .venv-deploy
pip install -r requirements.txt
重启 Dashboard 服务
重启 Relay 服务
检查 /api/health 和 /health
```

`--process-manager systemd-user` 适合当前团队服务器，因为 8766/8877 已经由
`gaworld-dashboard.service` 和 `gaworld-agent-relay.service` 托管。该模式会复用现有
systemd 服务，不会额外启动一组抢端口的进程。

如果是在没有 systemd 的普通机器上运行，可以去掉 `--process-manager systemd-user`，
CLI 会用 `runtime/services/*.pid` 自己管理进程。

## 状态检查

```bash
python scripts/deploy_services.py status \
  --repo "$HOME/GAWorld" \
  --process-manager systemd-user \
  --host 0.0.0.0 \
  --dashboard-port 8766 \
  --relay-port 8877
```

期望看到：

```text
dashboard: running=True healthy=True url=http://127.0.0.1:8766/api/health
relay:     running=True healthy=True url=http://127.0.0.1:8877/health
```

也可以直接 curl：

```bash
curl http://127.0.0.1:8766/api/health
curl http://127.0.0.1:8766/api/todos
curl http://127.0.0.1:8877/health
```

## 长期测试分支

测试循环脚本在：

```text
scripts/test_branch_loop.sh
```

服务器上的 `start_test_loop.sh` 应设置：

```bash
export TEST_BRANCH="Dev"
export TEST_INTERVAL_SECONDS="300"
export PYTHON_BIN="python3"
exec scripts/test_branch_loop.sh
```

这样服务器会持续拉取并测试 `Dev`，测试日志写入：

```text
output/test-logs/latest.log
```

## 自动部署

长期轮询远端分支，发现新 commit 后自动部署：

```bash
mkdir -p "$HOME/GAWorld/runtime/services"
nohup python "$HOME/GAWorld/scripts/deploy_services.py" watch \
  --repo "$HOME/GAWorld" \
  --branch Dev \
  --process-manager systemd-user \
  --host 0.0.0.0 \
  --dashboard-port 8766 \
  --relay-port 8877 \
  --interval 60 \
  > "$HOME/GAWorld/runtime/services/deploy-watch.log" 2>&1 &
```

watch 模式会在部署成功后记录：

```text
runtime/services/deployed-rev
```

后续是否需要部署以这个文件为准，而不是只看本地 `HEAD`。因此即使测试循环已经提前
`git pull Dev`，watch 仍然能识别“这个 commit 还没有重启到服务上”。

在团队服务器上建议用 user systemd 托管 watch：

```bash
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/gaworld-deploy-watch.service" <<'EOF'
[Unit]
Description=GAWorld Dev auto deployment watcher
After=network-online.target

[Service]
Type=simple
WorkingDirectory=%h/GAWorld
ExecStart=/usr/bin/python3 %h/GAWorld/scripts/deploy_services.py watch --repo %h/GAWorld --branch Dev --process-manager systemd-user --host 0.0.0.0 --dashboard-port 8766 --relay-port 8877 --interval 60 --skip-install
Restart=always
RestartSec=10

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now gaworld-deploy-watch.service
```

如果后续依赖变化频繁，可以去掉 `--skip-install`，让每次部署都执行
`pip install -r requirements.txt`。

如果使用本次集成分支验证：

```bash
nohup python "$HOME/GAWorld/scripts/deploy_services.py" watch \
  --repo "$HOME/GAWorld" \
  --branch integration/latest-dev-2026-09-04 \
  --process-manager systemd-user \
  --host 0.0.0.0 \
  --dashboard-port 8766 \
  --relay-port 8877 \
  --interval 60 \
  > "$HOME/GAWorld/runtime/services/deploy-watch.log" 2>&1 &
```

## 无 Git 同步重启

如果只想用服务器当前 checkout 重启服务：

```bash
python scripts/deploy_services.py restart \
  --repo "$HOME/GAWorld" \
  --host 0.0.0.0 \
  --dashboard-port 8766 \
  --relay-port 8877
```

## 数据位置

需要保留的数据：

```text
output/dashboard/todo_board.json
output/distributed/relay_state.json
runtime/services/*.pid
runtime/services/*.log
```

看板页面：

```text
http://<server>:8766/board
```

Dashboard：

```text
http://<server>:8766/dashboard
```

Relay：

```text
http://<server>:8877/health
```

## 访问控制（对外暴露前必读）

Dashboard 以仓库根目录提供静态文件。以点开头的路径（`/.env`、`/.git/…`）一律返回 404，
无需配置——此前它们可以被直接下载，其中 `.env` 含真实 API key。

静态文件同时是白名单：只放行 `/site/`、`/docs/`、`/video/public/`、`/output/population/`、
任意 `output/…/visualization/` 目录（回放 trace 与头像）、文档面板列出的根目录文档（`README.zh-CN.md`、`AGENTS.md`、`CHANGELOG.md`）以及 `/`、`/console`、`/dashboard`、`/board` 等页面入口。
源码、`dashboard_config.json`、`data/`、`output/memory` 等其余路径一律 404，数据只经 `/api/` 读取。

以 `--host 0.0.0.0` 暴露时，务必再设置访问令牌。令牌只从环境变量读取
（不放进 `dashboard_config.json`，因为 `POST /api/config` 能改写那个文件）：

```bash
# nohup / 手动启动：启动前导出
export GAWORLD_DASHBOARD_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"

# systemd-user：写进 gaworld-dashboard.service 的 [Service] 段
Environment=GAWORLD_DASHBOARD_TOKEN=<令牌>
```

设置后**所有**请求（API 与静态页）都需要令牌：

- 浏览器：打开一次 `http://<host>:8766/?token=<令牌>`，服务端写入 HttpOnly、SameSite=Strict 的
  cookie 并跳转去掉 URL 中的令牌，之后控制台正常使用（含 `/api/events/stream`）。
- 脚本：`Authorization: Bearer <令牌>`。
- 请求日志中的 `token=` 会被打码。

未设置时行为与以前相同（不鉴权），适合只绑 `127.0.0.1` 的本机使用。

### 多人账号（课堂 / 工作坊）

建城权限由管理员页面「名单 → 可以建城」独立控制，不需要管理员角色。新增邀请码默认勾选「可以建城」，
管理员可按需取消；命令行生成邀请码时使用 `python -m gaworld.accounts invite --can-create-city`。
已有账号可用 `python -m gaworld.accounts city-permission --nickname <昵称> --allow` 开启。
开启后仅可创建新城市并编辑自己创建的城市，已有公共城市及他人城市仍受所有权限制。

多人共用一台服务器时，使用 `python generative_city_sim.py dashboard --multi-user True` 开启账号模式。参数默认 False；省略参数或使用 `--multi-user False` 时，已有账号库不会自动限制单用户功能。
多用户模式启动时会检查账号库和管理员；运行中账号库丢失或不可用时返回 503，防止回退单用户模式。
可复用的配置和验收步骤见 [多用户服务器配置](../../deployment/multi-user/README.md)。

#### 每人使用自己的 API Key

多人实验服务器应启用个人密钥模式，在 Dashboard 服务环境中设置：

```ini
GAWORLD_LLM_SECRETS_PATH=/home/ft/.config/gaworld-credentials/personal.json
```

- 路径必须是 Git 仓库外的绝对路径，不接受符号链接。独立父目录权限 `0700`，密钥文件由服务创建为 `0600`。
- 重启 Dashboard 后，每位同学使用自己的账号登录，打开「配置 → 模型」，或直接打开
  `/site/dashboard/settings.html?tab=llm`，在对应模型下填写「我的 API Key」，保存后点击「测试连通性」。
  测试会真实调用模型一次，消耗本人额度；保存成功不等于密钥有效或余额充足。
- 普通账号和管理员均只能保存、替换、删除自己的密钥。接口不接收用户 ID，不回传明文；同一账号下
  相同协议和完整接口地址的模型复用一个密钥，接口地址改变则不会借用原密钥。
- 密钥不进入 `dashboard_config.json`、Git、浏览器本地存储或世界导出。服务器文件是权限保护的明文，
  不是加密保险库；服务器运维人员仍能读取，备份必须按敏感文件管理，并与账号数据库一起保留。
- 启用后付费模型只使用当前账号的密钥，不使用服务器环境变量、配置内嵌密钥或其他账号的密钥。
  缺失用户身份时拒绝借用任何密钥。仿真启动前检查所选模型；缺密钥时在重置数据、抓新闻之前报错。
- 仿真、采访及平行世界子进程沿用服务端设置的 `GAWORLD_USER_ID`；后台线程传递请求上下文。
  CLI 运维人员可用该变量代表指定账号运行，因此不得向不可信用户提供共享服务账号的 shell 权限。
  独立远程 Agent 不会通过 Relay 下载用户密钥，必须在其运行机器上自行配置凭据。
- 同学仍需新建并切换到自己的世界后启动仿真；共享默认世界仍只允许管理员启动。
- 「人口与群体」的参数体检对登录成员开放。切换到本人世界后，可生成人口、群体模拟、校验与导出，
  任务及最近一次人口按用户和世界隔离；生成文件只写入 `output/worlds/<id>/population/`，其他成员不可下载。
  每个普通用户的世界同时最多一个人口任务，每次最多 5000 人；群体模拟的模型选择、个人密钥及额度沿用本人设置。
  这些文件是独立实验产物，不覆盖城市模板或世界 seed。修改城市模板人口仍需建城权限及该城市所有权。
- 全局后端定义仍由管理员维护，个人密钥保存和已配置模型的连接测试对登录成员开放；成员不能测试任意临时接口。
- 切换到自己的世界后，成员可在同一页面选择默认模型、调整任务/居民模型路由并点「保存配置」。
  只写当前世界的配置，不改全站或其他人的设置。默认模型改变时，原本使用旧默认模型的任务同步切换，
  独立指定的其他模型保留；新任务生效，运行中的任务不热切换。共享默认世界及他人世界仍为只读。
  对应接口为 `POST /api/settings/llm/routing`，请求体 `{ "routing": { "default": "deepseek_flash" } }`；
  也支持 `tasks`、`agents`、`fallback`，模型名必须已存在。该接口不能新增服务商、修改 URL 或设置密钥。
- 个人密钥仅支持 HTTPS 的 OpenAI/Anthropic 兼容接口；不向 HTTP 接口发送个人密钥，不自动跟随模型接口重定向。
  Ollama 本地模型无需密钥；HTTP 的 OpenAI 兼容后端需要管理员配置 HTTPS 入口后才能保存个人密钥。
- 替换/删除在后续读取时生效，不中断已发出的模型请求。关闭该环境变量会恢复旧单人部署的环境变量密钥逻辑，
  多人服务器不得随意关闭。

```bash
python -m gaworld.accounts init --admin 老师                 # 建库 + 第一个管理员（交互输入密码）
python -m gaworld.accounts invite --count 30 --label 周三班  # 打印 30 个一次性邀请码（默认 14 天有效）
python -m gaworld.accounts invite --count 3 --can-create-city  # 这批人可以建立城市
python -m gaworld.accounts users
python -m gaworld.accounts reset --nickname 小王             # 打印一次性重置码（24 小时有效）
python -m gaworld.accounts city-permission --nickname 小王 --allow
```

- **教师控制台**：管理员登录后，控制台「系统」组里出现「教师控制台」页签——生成 / 作废邀请码、看名单（在线状态、
  今日与累计模型调用）、开关建城权限、重置密码、调整班级上限、查看并代为停止所有世界、向选定世界广播一个全员
  生活事件、导出多人共玩记录、看审计。下面的命令行和 `curl` 是同样功能的脚本入口。
- 学生打开 `http://<host>:8766/join?code=<邀请码>`，填昵称并**必须设置密码**（至少 8 位）；之后在 `/login` 用昵称 + 密码登录。
  忘记密码：管理员发重置码，学生打开 `/reset?code=<重置码>`。
- 账号库在 `output/accounts/accounts.sqlite`（可用 `GAWORLD_ACCOUNTS_DB` 改路径），不会被当作静态文件提供。
- `GAWORLD_DASHBOARD_TOKEN` 持有者仍是管理员，运维脚本照常用 `Authorization: Bearer`。
- **世界**：每个学生在控制台顶栏「管理世界」里新建自己的世界（选一座有居民的城市），居民会复制一份进
  `output/worlds/<id>/`，之后在这个世界里改配置、启停仿真、编辑居民都只影响自己。世界默认私有；可设为
  「班级」或「开放」让别人只读查看。顶栏下拉框切换当前世界（全浏览器生效）。
- **多人共玩**：把世界设为「开放」后，其他人切到这个世界，在「多人共玩」页签认领一位居民，写下他这一步做什么、
  对谁说什么，下一个 tick 生效；没人扮演的居民照常由模型驱动，玩家离开两分钟后居民自动交还。世界属主可在
  「管理世界」里设「每个 tick 等玩家（秒）」让课堂讨论跟得上（默认 0 = 不等）。
- 共享的默认世界所有人可读、只有管理员能改。采访、游戏、研究分析、人物蒸馏任何人可用；有建城权限的人可以
  建城并只能修改自己建的城。全局模型定义、切换默认世界的城市、生命事件、各类删除只限管理员；个人 API Key 和已配置模型的连通性测试对登录成员开放。大五人格可由世界属主在自己的世界里编辑（改的是该世界 `seed/` 下的副本），共享默认世界里仍只限管理员。
  规则见 `gaworld/accounts/policy.py`，设计见 `docs/proposals/2026-10-01-multi-user.md`。
- **同时运行的仿真数**：全服默认 4 个、每人 1 个（管理员不受个人上限），超出的自动排队、空出名额后按先后启动。
  管理员随时调整，无需重启：

  ```bash
  curl -X POST -H "Authorization: Bearer $GAWORLD_DASHBOARD_TOKEN" -H "Content-Type: application/json" \
       -d '{"max_concurrent_runs": 6, "max_runs_per_user": 1}' http://127.0.0.1:8766/api/worlds/settings
  ```
- **结果归属**：采访、研究方案、人物蒸馏、严肃游戏、政策仿真和各类游戏的结果只有创建者（和管理员）能看到、
  删除；严肃游戏的席位链接仍可发给别人入座。账号开启前留下的旧结果只有管理员可见。
- **大模型用量与配额**：每次模型调用都记一笔（`output/accounts/usage.jsonl`），管理员看
  `GET /api/auth/usage`（每人今日 / 累计调用次数）。可设每人每日上限（默认 0 = 不限），用完后学生不能再发起
  仿真、采访、游戏等新的模型工作（已在跑的不受影响）：

  ```bash
  curl -X POST -H "Authorization: Bearer $GAWORLD_DASHBOARD_TOKEN" -H "Content-Type: application/json" \
       -d '{"daily_llm_calls_per_user": 2000}' http://127.0.0.1:8766/api/worlds/settings
  ```
- 每个写请求都记入审计；管理员可读 `GET /api/auth/audit`。
- **手机进入**：「管理世界」里给出短链 `http(s)://<host>/play/<世界编号>`，投到屏幕上（或做成二维码）即可——
  手机登录后直接进入这个世界的「多人共玩」页，不必操作桌面版的世界切换器。窄屏下先显示「我扮演的居民」和
  它此刻在做什么；手机从后台回来时立即续租。

### 分布式世界：一个世界的居民分散在多台电脑上

世界属主在「管理世界 → 分布式节点」里添加节点：起个名字、写上它负责的居民编号（如 `11-20, 25`），
得到一行只显示一次的命令。在那台电脑上（有一份 GAWorld 代码、装好依赖、**配好它自己的模型密钥**）运行：

```bash
python -m gaworld.cluster join https://gaworld.example.edu --token w1a2b3c4d.n1.xxxxxxxx
```

- 节点进程一直挂着：世界开始运行时，它下载世界包（配置、居民、城市；不含任何密钥）到
  `output/nodes/<世界编号>/`，跑分给自己的居民；世界停止它也停止；Ctrl+C 退出。
- 所有请求都是**节点 → 服务器**，节点在 NAT、校园网、手机热点后面都可以，只要能访问服务器地址。
  服务器上不需要再开 8877：节点的中继、tick 同步、玩家行动、记录回传都走控制台同一个端口（`/api/cluster/…`）。
- 没分出去的居民仍在服务器上跑，服务器至少要留一位；分配改动在下次运行时生效。
- 玩家照常在「多人共玩」里操作任何居民，不论它在哪台机器上；节点上的动态回传到同一个现场流。
- 每个 tick 各机器互相等，最多等「每个 tick 最多等慢节点」秒（默认 60，0 = 不等），慢机器或掉线的机器
  不会让世界停下。节点的模型调用不计入服务器的用量与配额。
- 节点上的状态 CSV、记忆、可视化轨迹留在节点本机，分析页与回放只覆盖服务器上的居民。
- 移除节点即吊销令牌，节点进程随之退出。设计见 `docs/proposals/2026-10-02-distributed-worlds.md`。

## 反向代理注意事项

`/board` 页面依赖这些路径都转发到 8766：

```text
/board
/dashboard
/api/todos
/api/todos/create
/api/todos/create-form
/api/todos/update
/api/todos/clear
/site/
/output/
/video/
```

分布式世界的节点与手机短链还需要 `/api/cluster/`、`/play/` 两个前缀（都在 8766 上）；节点上传记录单次最多 1 MB，
`client_max_body_size` 不要低于 2m。

如果 `/api/todos` 返回 HTML，浏览器会报 `Unexpected token '<'`；如果 `/api/todos/create-form` 返回 Nginx `405 Not Allowed`，说明 POST 没有代理到 8766。

Relay 如果走路径前缀，例如 `/agent-relay/`，反向代理需要把前缀剥掉后再转发到 8877，因为服务端实际路径是：

```text
/health
/register
/directory
/message/send
/message/poll
/social/snapshot
```
