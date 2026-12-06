# 排面 · 多桌筵席宴牌跨场地错放复核

东园宴务组每天为青玉厅和松宴厅准备多桌活动。两厅会沿用 A-01 座码，纸质座次稿经常修订，移牌后旧巡查表容易被误用。本服务保存每版座次、按实物编号录厅和座码，用历史离线布置公告辅助筛查错厅，按当前两厅巡查签开放。演示使用虚构称谓和座次。

| 角色 | 业务权限 |
|---|---|
| admin | 激活座次修订和签开厅 |
| operator | 录临牌、实际摆位、异动及厅巡查，提交复核 |
| viewer | 读布局、当前待办和开放单 |

## 当班操作

1. 16:00 值班查 `DY-EVENING` 的厅桌布局。青玉厅和松宴厅各有 `A-01`。
2. 16:10 管理员导入座次稿第一版，青玉厅为迎宾主桌，松宴厅为志愿后勤。
3. 16:15 登记两块实物宴牌，在松宴厅发现迎宾主桌牌也放到了 A-01。
4. 16:20 提交历史公告文本复核，模型建议青玉厅，实际巡查以座次稿为据。
5. 16:23 更正牌位后，两厅分别完成第一版的巡查。
6. 16:25 收到第二版座次，迎宾牌换到青玉厅 A-02。第一版巡查失效。
7. 16:30 重新摆牌并提交双方厅巡查，签开放。开厅单保存两张巡单和对应摆位指纹。

初始化预置两个厅、复用的座号和八条历史公告。宴席稿与实物操作由 API 录入。

## 运行

```sh
cp .env.example .env
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
```

地址用 `docker compose port gateway 80` 查，访问 `GET /health` 和 `GET /openapi.json`。 `POST /auth/login` 收 `username`、`password`；后续请求带 Bearer Token。默认账号 `admin`、`operator`、`viewer`，密码分别为 `admin-wangxu-demo`、`operator-wangxu-demo`、`viewer-wangxu-demo`。

- `GET /banquets/DY-EVENING` 查看厅布置、巡查及开放状态。
- `POST /banquets/DY-EVENING/roster-editions` 录座次稿并携带其期望原版本。
- 值班员走 `/banquets/{code}/placards`、`/placards/{code}/sightings` 和 `/placards/{code}/hall-reviews` 写牌和提交文本复核。
- `GET /banquets/{code}/floor` 对比现状与当前稿，`POST /banquets/{code}/halls/{hall}/sweeps` 各自巡查，管理员用 `/banquets/{code}/opening` 签发。

## 寻牌值班

值班员按当班名额（`quota`）派发有连续编号的寻牌，兼顾"早查错厅嫌疑大的"和"别让老缺牌空等"：

1. `POST /tracing/shifts` 开班（同宴席同时只许一个在值班次），`POST /tracing/shifts/{code}/handover` 交班。
2. `POST /tracing/items` 登记新报疑似错厅牌：综合称谓分厅模型的期望厅分数与最近实物摆位见证算 0~1 嫌疑分（高/中/低），并把候选厅快照、座次稿版本和中文缘由落库。模型样本不足时记 `model_error`，按中性嫌疑处理。
3. 待查队列分两条：`new_suspect`（新报）与 `carryover`（上一班落选）。`POST /tracing/claims` 领牌——剩余名额够两块时两条队列各保一席并交替派发；同队列内按"嫌疑分 + 等待时长权重"排序。可传 `placard` 指定牌号，但必须落在当前保留席的队列，否则 409 提示先领另一类。
4. 领牌返回连续编号（`claim_no`）、票号 `ticket_ref` 和写清缘由的 `reason`（队列类别、嫌疑档位、等待时长、模型依据）。
5. 并发与一致性由数据库保证：班次行 `FOR UPDATE` 串行化领取，`tracing_claims` 对 `(shift,item)`、`(shift,placard)`、`(shift,claim_no)` 建唯一约束，同牌一班只派一次，两人同时提交共用同一批名额。
6. 晚到的找回通过 `POST /placards/{code}/sightings` 写入实物见证后，按牌号自动把待查项置为 `withdrawn` 并记录见证 id；已领过的牌不释放、仍占当班名额。
7. 交班时所有未找回项（含已领未找回）转为下一班 `carryover`；交班后开 open 新班次仍可继续派这些牌。分厅模型只产生嫌疑快照，不写入 `placard_sightings`，因此推测厅别不算摆位见证。
8. `GET /tracing/board/{code}` 看在值班次、各状态计数与领牌流水，`GET /tracing/items/{code}` 列全部待查项。

| 组件 | 用途 |
|---|---|
| Python 3.12 / FastAPI | 宴务、权限和开放接口 |
| scikit-learn | 字符 n-gram TF-IDF、ComplementNB |
| PostgreSQL | 坐席、版本、实物、巡单与签发 |
| Redis | worker 心跳 |
| Nginx | HTTP 网关 |
| Docker Compose | 服务隔离及健康检查 |

`.env.example` 提供端口、数据库、JWT 和种子控制。初次可设置 `DEMO_ADMIN_PASSWORD`、`DEMO_OPERATOR_PASSWORD`、`DEMO_VIEWER_PASSWORD`，关闭样例用 `SEED_DEMO=false`。本机安装 `backend/requirements.txt`，配置 `DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`、`PROJECT_ID`，运行 `uvicorn main:app` 和独立 `python -m core.queue_worker`。

## 模型和实现

将各厅历史布置公告及当前称谓向量化，使用字符 2 至 4 gram 和次线性词频的 TF-IDF。ComplementNB 按其他类别的特征计数估计类别倾向，返回各厅候选分数及训练摘要。每厅三条有效样例是最低要求。无已知词或头名分数低于 0.58 只保留候选列表。开放看实物位置与座次稿，并核对每厅当前巡查指纹。

`backend/domain/` 含宴席、座次、实物宴牌、巡查和开厅模块。 `backend/migrations/` 定义实体和复合外键，`backend/core/` 提供基础设施。当前牌位状态 `CardStatus` 见 `domain/contracts.py` 与 `domain/floor_state.py`。MIT License，见 [LICENSE](LICENSE)。
