# API 通知系统设计与实现

这是一个内部 HTTP 通知服务的最小可行实现。业务系统把外部 API 通知请求提交给本服务，本服务负责持久化任务、异步投递、失败重试和状态查询。

## 问题理解

多个内部业务系统在关键事件发生时需要通知外部系统，例如广告系统、CRM、库存系统。不同外部供应商的 URL、Header 和 Body 格式不同。业务系统本身不关心外部 API 的具体返回内容，只希望通知请求能稳定、可靠地送达。

因此，这个服务的核心职责不是处理外部业务语义，而是提供一个可靠的 HTTP 投递通道。

## 技术栈

- FastAPI：提供 HTTP API
- MySQL：持久化通知任务
- SQLAlchemy：封装 MySQL 单表访问
- httpx：执行外部 HTTP 投递
- 应用内 worker：扫描待投递任务并执行重试

## 系统边界

本系统解决：

- 接收业务系统提交的外部 HTTP 通知任务
- 将通知任务持久化到 MySQL
- 异步调用目标 HTTP API
- 对网络错误、超时、部分 HTTP 状态码进行重试
- 记录任务状态、重试次数和最后一次失败原因
- 提供任务状态查询和手动重试接口

本系统暂不解决：

- 不保证恰好一次投递。HTTP 超时后无法判断外部系统是否已经处理请求。
- 不判断外部供应商的业务语义，只根据 HTTP 状态码和网络错误做投递判断。
- 不做供应商模板中心。第一版由业务系统直接提交完整 URL、Header 和 Body。
- 不做分布式 worker、分布式锁、复杂权限、多租户隔离和管理后台。
- 不替外部系统解决幂等问题。调用方应传入稳定的 `event_id`，必要时放入 `Idempotency-Key`。

## 架构

```mermaid
flowchart LR
    A["业务系统"] --> B["POST /notifications"]
    B --> C["MySQL notification_tasks"]
    D["Delivery Worker"] --> C
    D --> E["外部 HTTP API"]
    F["GET /notifications/{id}"] --> C
```

## 数据模型

第一版只使用一张业务表：

```sql
CREATE TABLE notification_tasks (
  id BIGINT PRIMARY KEY AUTO_INCREMENT,
  event_id VARCHAR(128) NOT NULL,
  target_url VARCHAR(1024) NOT NULL,
  method VARCHAR(16) NOT NULL,
  headers_json JSON NULL,
  body_json JSON NULL,
  status VARCHAR(32) NOT NULL,
  attempt_count INT NOT NULL DEFAULT 0,
  max_attempts INT NOT NULL DEFAULT 5,
  next_retry_at DATETIME NULL,
  last_error TEXT NULL,
  created_at DATETIME NOT NULL,
  updated_at DATETIME NOT NULL,
  KEY idx_status_next_retry_at (status, next_retry_at),
  KEY idx_event_id (event_id)
);
```

状态包括：

- `pending`：等待投递或等待下一次重试
- `processing`：正在投递
- `succeeded`：投递成功
- `failed`：达到失败条件，不再自动重试

## 单表操作原则

本实现刻意把所有数据操作拆成单表操作组合：

- 创建任务：只 `insert notification_tasks`
- 查询任务：只 `select notification_tasks`
- 拉取待投递任务：只 `select notification_tasks`
- 标记处理中：只 `update notification_tasks`
- 标记成功：只 `update notification_tasks`
- 标记重试：只 `update notification_tasks`
- 标记最终失败：只 `update notification_tasks`
- 手动重试：只 `update notification_tasks`

如果未来增加 `delivery_attempts` 投递日志表，也会在应用层组合为“先插入日志，再更新任务状态”的两个单表操作，避免第一版过早引入复杂跨表事务。

## 可靠性语义

本系统选择 **至少一次投递**。

原因是 HTTP 调用存在不确定性：如果本服务请求超时，外部系统可能已经收到并处理了请求，只是响应没有返回。因此系统可以尽力重试，但不能承诺不会重复投递。

为了管理重复投递风险：

- 业务系统提交稳定的 `event_id`
- 调用外部系统时可在 Header 中传入 `Idempotency-Key`
- 外部系统或业务侧基于事件 ID 做去重

## 失败处理策略

投递结果按以下规则处理：

- `2xx`：成功，任务进入 `succeeded`
- `408` / `429` / `5xx`：认为是临时失败，进入重试
- 网络错误 / 超时：认为是临时失败，进入重试
- 其他 `4xx`：认为请求本身有问题，直接进入 `failed`

重试使用指数退避：

- 第 1 次失败后约 60 秒再试
- 之后按 2 倍增长
- 最大间隔限制为 1 小时
- 达到 `max_attempts` 后进入 `failed`

外部系统长期不可用时，任务不会无限重试，而是进入失败状态，保留最后一次错误原因。后续可以通过人工排查后调用手动重试接口。

## API

### 创建通知任务

```http
POST /notifications
```

请求示例：

```json
{
  "event_id": "user_registered_123",
  "target_url": "https://vendor.example.com/callback",
  "method": "POST",
  "headers": {
    "Content-Type": "application/json",
    "Idempotency-Key": "user_registered_123"
  },
  "body": {
    "user_id": 123,
    "source": "ad_vendor_a"
  },
  "max_attempts": 5
}
```

### 查询任务

```http
GET /notifications/{id}
```

### 手动重试

```http
POST /notifications/{id}/retry
```

### 健康检查

```http
GET /health
```

## 本地运行

1. 创建 MySQL 数据库和表：

```bash
mysql -uroot -p < sql/init.sql
```

2. 安装依赖：

```bash
pip install -r requirements.txt
```

3. 配置环境变量：

```bash
cp .env.example .env
```

根据本地 MySQL 修改 `.env` 中的 `DATABASE_URL`。

4. 启动服务：

```bash
uvicorn app.main:app --reload
```

服务启动后访问：

- API 文档：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/health`

## 第一版取舍

没有使用消息队列，是因为第一版的重点是把“可靠投递”的关键闭环做清楚：任务落库、异步投递、失败重试、状态可查。引入 Kafka 或 RabbitMQ 会提升系统能力，但也会增加部署和运维复杂度。

没有实现供应商模板中心，是因为模板管理涉及配置版本、字段映射、权限和发布流程。MVP 阶段允许业务系统直接提交完整 HTTP 请求描述，更简单直接。

没有实现投递日志表，是因为当前任务表已经能表达核心状态。未来需要审计、统计和排障时，可以增加 `delivery_attempts` 表。

## 未来演进

如果流量或复杂度显著增长，可以按以下方向演进：

1. 将应用内 worker 替换为消息队列消费者，提升削峰和扩展能力。
2. 增加 `delivery_attempts` 表，记录每次投递请求、响应状态和耗时。
3. 增加供应商配置中心，统一管理不同外部系统的 URL、认证方式和字段模板。
4. 增加告警和死信处理，对长期失败任务进行人工介入。
5. 增加分布式任务抢占机制，支持多个 worker 安全并发。
6. 增加限流和熔断，避免外部系统故障时拖垮本服务。

## AI 使用

详见 [AI_USAGE.md](AI_USAGE.md)。
