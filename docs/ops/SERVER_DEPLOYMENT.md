# GAWorld 服务器部署与自动部署 CLI

> **类型**：运维 ｜ **状态**：✅ 可用 ｜ **更新**：2026-12-13 ｜ [文档索引](../README.md)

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
无需配置，此前它们可以被直接下载，其中 `.env` 含真实 API key。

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

- **教师控制台**：管理员登录后，控制台「系统」组里出现「教师控制台」页签，生成 / 作废邀请码、看名单（在线状态、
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
- **手机进入**：「管理世界」里给出短链 `http(s)://<host>/play/<世界编号>`，投到屏幕上（或做成二维码）即可：
  手机登录后直接进入这个世界的「多人共玩」页，不必操作桌面版的世界切换器。窄屏下先显示「我扮演的居民」和
  它此刻在做什么；手机从后台回来时立即续租。

### 分布式世界：一个世界的居民分散在多台电脑上

主服务器运行控制台和一部分居民的仿真。其他机器分别运行各自的居民，共用同一个世界的时间、环境和消息中继。
先按上面的「多人账号」说明初始化账号，在主服务器以 `--multi-user True` 启动控制台。
主服务器上的仿真进程通过 `127.0.0.1` 连接控制台。建议用 HTTPS 反向代理向其他机器提供访问，
并用节点能访问的地址打开控制台，防止生成的加入命令指向节点自己的 `localhost`。
登录后选择自己创建的世界，进入「管理世界 → 分布式节点」，为每台机器添加一个节点，选择分配方式。

- **自动均分**无需填写编号。启动时，主服务器和已连接的自动节点按本轮居民名单轮流分配。
  例如 4 位居民和 2 个在线自动节点，主服务器运行 1、4 号，节点 A 运行 2 号，节点 B 运行 3 号。
  居民比机器少时，多出的节点保持待命。只有自动节点且全都离线时，主服务器单机运行。
- **手动指定**填写居民编号（如 `11-20, 25`）。手动分配先于自动均分，离线也保留名额，主服务器至少要留一位本轮居民。
  如果某台机器只能在开跑后加入，可以预先给它指定居民。连接前这部分居民不会行动。

每个节点都有一行只显示一次的加入命令。把各自的命令交给对应的**可信机器**，不要共用令牌。节点会收到世界的居民档案和城市文件。
在每台机器上使用相同版本的 GAWorld，安装依赖并配置本机可用的模型，然后运行控制台给出的命令，例如

```bash
python -m gaworld.cluster join https://gaworld.example.edu --token w1a2b3c4d.n1.xxxxxxxx
```

也可以将令牌放在节点的 `GAWORLD_NODE_TOKEN` 环境变量中，省略命令里的 `--token`。
所有请求都从节点发往控制台的 `/api/cluster/…`，服务器无需另开 8877 端口。节点使用本机的模型配额。

1. **先连接节点。** 保持命令运行，在「管理世界」中确认各节点在线并检查分配预览。
   点「调整分配」可切换分配方式，不用换令牌。
2. **从控制台启动。** 节点下载世界包，开始运行自己的居民。每轮启动后分工固定，新增自动节点、修改分配都在下一轮生效。
   面板每 5 秒刷新，可查看本轮分工、各机仿真时刻、等待中的节点以及下轮预览。预览随在线情况变化。
3. **观察同步。** 主服务器统一日历和运行种子。使用内置环境时，主服务器发布每天或每期的环境，日内事件按日期和时刻生成。
   各机提交居民日程中的时刻，服务器合并成一份时间表。所有机器在每个时刻开始和每天结算后同步，快进模式按结算段同步。
   跨机消息在接收方下一次轮询时可见。显式启用外部环境服务时，环境仍由该服务负责。
4. **结束运行。** 手动停止后，节点在收到停止状态时结束仿真。服务器正常跑完时，已到达同一末步的节点还有约 10 秒完成本机写盘。
   节点命令继续等待下一轮，用 Ctrl+C 退出。移除节点会立即吊销令牌，原分配的居民到下一轮才重新分配。

#### 重置、续跑与断网

- **续跑时建议保持原有分工。** 有历史进度的主服务器会通知节点本轮从哪一天开始。进度落后的节点按主服务器日期开始，不补演缺失的历史。
  节点进度超前时会拒绝倒退，请检查存档与分工。时钟同步不迁移居民记忆、状态或轨迹。调整自动节点数量可能改变居民所在机器。
- 启动时已连接的节点有最多 10 秒加入首轮同步。每次同步默认最多等 60 秒，节点超过 30 秒没有心跳便不再等待。
  日程收集超时时，使用已收到的时刻，晚到的节点沿用该时间表。设为 0 可关闭日程合并和每步等待，续跑时仍先确认起始日。
  暂时无法获取共享环境时，节点会记录警告并按本地规则运行，下一期再尝试同步。控制台提示居民暂未运行时，请检查对应节点，服务器不会在中途接管。
- 节点文件位于 `output/nodes/<世界编号>/`。升级后请先用该目录原来的节点接入，以便沿用旧状态。同一份代码里额外启动的节点会使用独立子目录。
  「重置后运行」成功后，节点改用 `generations/<重置编号>/<节点编号>/`，即使重置当时离线，重连也会使用新目录。普通续跑沿用同一目录。
  旧目录保留在本机。分析与回放仍主要覆盖服务器上的居民。
- 下载超时或世界包损坏时，节点先等 2 秒再试，后续间隔逐次加倍，上限 30 秒。已经退出的仿真不会在同一轮自动重启。
- 玩家操作在节点写入本地队列后确认。记录按 UTF-8 字节数分批上传，单次最多 1 MiB。超出单次容量的单行记录会留在节点并输出警告，不影响后续记录。
  同一轮内，网络恢复后节点补传，服务器按节点和批次去重。切换到下一轮后未发出的旧记录只留在本机。
- 建议同时更新控制台和节点。旧客户端仍可连接，但不具备新协议的确认与跨轮检查。回执、消息和待发操作保存在内存里，进程重启后无法保证补发。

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
