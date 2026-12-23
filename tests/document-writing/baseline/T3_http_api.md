# 订单支付回调接口说明

本文档面向外部商户后端开发工程师，说明**支付网关异步回调通知接口（Order Notify API）**的通信协议、安全校验规范、请求参数、响应与重试机制及接入实践，用于指导商户侧回调接收服务的开发与联调。

---

## 1. 接口概述

当订单支付状态发生变更（支付成功、已退款或已关闭）时，支付网关服务端会主动向商户侧配置的回调地址发送异步通知请求。商户业务系统需完成验签、参数校验及幂等业务处理，并在超时时间内返回约定响应。

| 项目 | 说明 |
| --- | --- |
| 接口名称 | 支付网关异步回调通知接口（Order Notify API） |
| 调用方向 | 支付网关（服务端） -> 商户业务系统（接收端） |
| 通信协议 | HTTPS |
| 请求方法 | `POST` |
| 回调地址 | 由商户业务系统提供并在支付网关侧配置（下文示例路径为 `/api/v1/payment/notify`） |
| `Content-Type` | `application/json; charset=utf-8` |
| 请求超时时间 | `5` 秒（网关等待商户返回完整响应的最大时长） |
| 安全机制 | 请求头时间戳防重放（`X-Timestamp`，±300 秒） + `HMAC-SHA256` 签名校验（`X-Signature`） |

---

## 2. 安全校验规范

为防止请求伪造、报文篡改和重放攻击，商户系统在处理任何业务逻辑之前，**必须**对每次回调请求执行时间戳校验和签名校验。

### 2.1 HTTP 请求头

| 请求头名称 | 是否必填 | 说明 |
| --- | --- | --- |
| `Content-Type` | 必填 | 固定为 `application/json; charset=utf-8` |
| `X-Timestamp` | 必填 | Unix 秒级时间戳（十进制整数字符串），允许与商户服务器当前时间偏差 `±300` 秒 |
| `X-Signature` | 必填 | 请求签名，使用商户密钥对 `timestamp + "." + raw_body` 计算得到的 `HMAC-SHA256` 十六进制小写字符串 |

### 2.2 验签与防重放流程

商户服务端收到回调请求后，按以下步骤进行校验：

1. **检查请求头完整性**：确认 `X-Timestamp` 与 `X-Signature` 均存在且非空，且 `X-Timestamp` 为合法的 Unix 秒级整数。
2. **校验时间戳窗口（防重放）**：获取商户服务器当前 Unix 秒级时间戳 `now`，校验满足：
   ```text
   |now - int(X-Timestamp)| <= 300
   ```
   若超出 `±300` 秒范围，视为非法或过期请求，拒绝处理并返回 HTTP `401` 及 `{"code":"INVALID_SIGNATURE"}`。
3. **构造待签名原文**：读取 HTTP 请求的**原始请求体字节流（`raw_body`）**，按如下规则拼接：
   ```text
   signing_payload = X-Timestamp + "." + raw_body
   ```
   > **注意**：`raw_body` 必须为网络收到的原始报文体，**切勿**将 JSON 反序列化后再重新序列化拼接，否则字段顺序、空白字符或转义差异会导致验签失败。
4. **计算预期签名**：使用支付网关分配给商户的**商户密钥（Secret Key）**，对 `signing_payload` 计算 `HMAC-SHA256` 摘要，并将结果转换为**十六进制小写字符串**。
5. **比对签名**：将计算得到的预期签名与请求头中的 `X-Signature` 进行**常量时间比对**（避免时序侧信道风险）。若不一致，立即终止处理并返回 HTTP `401` 及 `{"code":"INVALID_SIGNATURE"}`。

### 2.3 验签参考实现（Python 3）

```python
import hashlib
import hmac
import time


def verify_callback_signature(
    timestamp_header: str,
    signature_header: str,
    raw_body: bytes,
    merchant_secret: str,
    max_skew_seconds: int = 300,
) -> bool:
    """校验回调请求的 X-Timestamp 窗口与 X-Signature 签名。"""
    if not timestamp_header or not signature_header:
        return False
    if not timestamp_header.isdigit():
        return False

    # 1. 校验时间窗口（允许偏差 ±300 秒）
    now_ts = int(time.time())
    if abs(now_ts - int(timestamp_header)) > max_skew_seconds:
        return False

    # 2. 按 `timestamp + "." + raw_body` 构造待签名原文
    signing_payload = timestamp_header.encode("utf-8") + b"." + raw_body

    # 3. 使用商户密钥计算 HMAC-SHA256 十六进制小写签名
    expected_signature = hmac.new(
        merchant_secret.encode("utf-8"),
        signing_payload,
        hashlib.sha256,
    ).hexdigest()

    # 4. 常量时间比对（要求 X-Signature 为十六进制小写）
    return hmac.compare_digest(expected_signature, signature_header)
```

---

## 3. 请求参数说明

请求体为 UTF-8 编码的 JSON 对象，各字段定义如下：

### 3.1 请求体字段表

| 字段名 | 类型 | 是否必填 | 约束条件 | 说明 |
| --- | --- | --- | --- | --- |
| `event_id` | `string` | 必填 | 最长 `64` 字符 | 全局唯一事件号，用于商户侧幂等去重 |
| `order_no` | `string` | 必填 | 最长 `32` 字符 | 商户订单号 |
| `status` | `string` | 必填 | 枚举：`PAID` / `REFUNDED` / `CLOSED` | 订单当前状态，见下方枚举说明 |
| `amount_fen` | `integer` | 必填 | `>= 1` | 实付金额，单位：分 |
| `paid_at` | `string` | 可选 | RFC3339 时间戳 | 支付完成时间，**仅当 `status` 为 `PAID` 时返回** |

### 3.2 `status` 枚举说明

| 枚举值 | 含义 | `paid_at` 字段说明 |
| --- | --- | --- |
| `PAID` | 支付成功 | 返回 RFC3339 格式支付完成时间（例如 `2026-12-23T08:02:00+08:00`） |
| `REFUNDED` | 已退款 | 不返回 |
| `CLOSED` | 已关闭 | 不返回 |

### 3.3 参数校验要求

验签通过后，商户系统应对 JSON 请求体执行格式与边界校验：

- 请求体必须为合法 JSON 对象。
- `event_id`、`order_no`、`status`、`amount_fen` 缺失、类型不符、长度超限、`status` 不在枚举范围内或 `amount_fen < 1` 时，应判定为参数非法，返回 HTTP `400` 及 `{"code":"BAD_REQUEST"}`。
- 当 `status` 为 `PAID` 且包含 `paid_at` 时，应按 RFC3339 格式解析时间；同时建议结合商户本地订单数据核对 `order_no` 与 `amount_fen` 是否一致。

---

## 4. 响应规范与重试机制

### 4.1 商户响应规范

支付网关依据商户返回的 HTTP 状态码及响应体判断投递结果，商户侧必须严格按以下约定返回响应：

| 处理场景 | HTTP 状态码 | 响应体（JSON） | 是否触发网关重试 |
| --- | --- | --- | --- |
| 处理成功（含重复 `event_id` 幂等命中） | `200` | `{"code":"OK"}` | 否 |
| 参数非法 | `400` | `{"code":"BAD_REQUEST"}` | 否 |
| 签名校验失败（含时间戳偏差超限） | `401` | `{"code":"INVALID_SIGNATURE"}` | 否 |
| 商户内部临时故障（如数据库/下游暂时不可用） | `500` | 建议返回简短错误说明（网关以状态码 `500` 判定） | 是 |

> **响应头建议**：返回 JSON 响应时设置 `Content-Type: application/json`。

### 4.2 重试策略与超时控制

- **触发条件与重试间隔**：当商户返回 HTTP `500` 时，支付网关将按固定阶梯间隔**最多重试 4 次**（不含首次通知）：

| 重试次数 | 距离上一次投递的等待间隔 |
| --- | --- |
| 第 1 次重试 | `15` 秒（15s） |
| 第 2 次重试 | `60` 秒（60s） |
| 第 3 次重试 | `300` 秒（300s / 5 分钟） |
| 第 4 次重试 | `1800` 秒（1800s / 30 分钟） |

- **5 秒超时约束**：单次请求超时时间为 **5 秒**。请确保回调接口轻量化，避免在同步链路中执行耗时操作（如同步调用慢外部接口、大事务锁表等）。推荐模式为：**验签 -> 参数校验 -> 幂等落库（或入可靠消息队列） -> 立即返回 HTTP `200` 及 `{"code":"OK"}` -> 异步执行后续履约逻辑**。

---

## 5. 请求与响应报文示例

### 5.1 回调请求示例（已核实）

```http
POST /api/v1/payment/notify HTTP/1.1
Host: merchant.example.com
Content-Type: application/json; charset=utf-8
X-Timestamp: 1735000120
X-Signature: 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08

{"event_id":"evt_20261223_0001","order_no":"ORD202612230088","status":"PAID","amount_fen":12800,"paid_at":"2026-12-23T08:02:00+08:00"}
```

### 5.2 处理成功响应示例（已核实）

包含首次处理成功及重复 `event_id` 幂等命中两种场景：

```http
HTTP/1.1 200 OK
Content-Type: application/json

{"code":"OK"}
```

### 5.3 异常响应示例

**签名校验失败（HTTP 401）**：

```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json

{"code":"INVALID_SIGNATURE"}
```

**参数非法（HTTP 400）**：

```http
HTTP/1.1 400 Bad Request
Content-Type: application/json

{"code":"BAD_REQUEST"}
```

**商户内部临时故障（HTTP 500，触发网关重试）**：

```http
HTTP/1.1 500 Internal Server Error
```

---

## 6. 幂等处理与对接注意事项

1. **严格基于 `event_id` 实现幂等去重**
   - 网络抖动或故障重试可能导致同一通知被投递多次。商户系统须以 `event_id` 为唯一键建立持久化去重机制（例如数据库唯一索引），并在同一事务内完成去重记录与订单状态更新。
   - 若检测到 `event_id` 已处理过，**禁止重复入账、重复发货或重复退款**，且必须直接返回 HTTP `200` 及 `{"code":"OK"}`，以终止网关后续重试。
2. **正确区分状态码语义**
   - 仅在可恢复的商户内部临时故障（如数据库连接池耗尽、短时依赖超时）时返回 HTTP `500`，使网关按 `15s / 60s / 300s / 1800s` 自动重试。
   - 验签失败必须返回 `401`（`{"code":"INVALID_SIGNATURE"}`），参数格式或字段非法必须返回 `400`（`{"code":"BAD_REQUEST"}`），避免将确定性错误误报为 `500` 引发无效重试。
3. **保持服务器时钟同步**
   - 由于 `X-Timestamp` 允许偏差范围为 `±300` 秒，商户回调服务器应开启 NTP 自动校时，避免系统时钟漂移导致合法通知被误拒。
4. **以“分”为单位核对金额**
   - `amount_fen` 为整数类型（单位：分，且 `>= 1`），业务核对时建议直接使用整数比较，避免浮点元/分换算引入精度误差。
5. **保留原始请求体用于验签**
   - 若使用 Web 框架或网关中间件（如 JSON Body Parser），请先缓存原始请求字节流用于计算 `X-Signature`，校验通过后再解析 JSON 字段。

### 上线前自查清单

- [ ] 已使用 HTTPS 部署回调接口，且证书有效。
- [ ] 已校验 `X-Timestamp` 在 `±300` 秒时间窗口内，且服务器启用了 NTP 校时。
- [ ] 已使用原始请求体字节流计算 `HMAC-SHA256`（十六进制小写），并采用常量时间比对 `X-Signature`。
- [ ] 已校验必填字段、字段长度、`status` 枚举值（`PAID` / `REFUNDED` / `CLOSED`）及 `amount_fen >= 1`，正确处理仅在 `status=PAID` 时返回的 `paid_at`。
- [ ] 已基于 `event_id` 实现持久化幂等去重，重复回调能稳定返回 HTTP `200` 及 `{"code":"OK"}`。
- [ ] 接口响应时间稳定控制在 `5` 秒以内，并已分别验证 `200` / `400` / `401` / `500` 四类响应及 500 重试恢复流程。
