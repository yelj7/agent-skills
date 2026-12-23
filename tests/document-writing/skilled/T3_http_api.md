# 订单支付回调接口说明

## 接口概述

支付网关异步回调通知接口（Order Notify API）用于支付网关向商户业务系统异步推送订单支付状态变更通知。订单状态变更后，支付网关主动向商户提供的接收地址发起HTTPS POST请求，商户业务系统校验请求并完成业务处理后返回应答。

| 项目 | 说明 |
|---|---|
| 接口名称 | 支付网关异步回调通知接口（Order Notify API） |
| 调用方向 | 支付网关（服务端）向商户业务系统（接收端）推送 |
| 通信协议 | HTTPS |
| 请求方法 | POST |
| 报文格式 | UTF-8编码的JSON |
| 超时时间 | 5秒 |

## 请求规范

### HTTP头

支付网关发送回调请求时携带以下HTTP头，商户接收端须解析这些请求头以确认报文格式并校验请求来源。

| 名称 | 必填 | 说明 |
|---|---|---|
| `Content-Type` | 是 | 固定为`application/json; charset=utf-8` |
| `X-Timestamp` | 是 | Unix秒级时间戳，允许时间偏差为±300秒 |
| `X-Signature` | 是 | HMAC-SHA256十六进制小写签名，校验规则见“安全校验”一节 |

### 正文字段

请求正文为UTF-8编码的JSON对象，字段定义如下。

| 字段名 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `event_id` | `string` | 是 | 最长64字符 | 全局唯一事件号，用于幂等去重 |
| `order_no` | `string` | 是 | 最长32字符 | 商户订单号 |
| `status` | `string` | 是 | `PAID`、`REFUNDED`、`CLOSED` | 订单状态：`PAID`表示已支付，`REFUNDED`表示已退款，`CLOSED`表示已关闭 |
| `amount_fen` | `integer` | 是 | `>=1` | 实付金额，单位为分 |
| `paid_at` | `string` | 否 | RFC3339时间戳 | 支付完成时间，仅`status`为`PAID`时返回 |

## 安全校验

商户接收端在更新订单状态前，须校验时间戳有效性与请求签名，以确认回调请求来自支付网关且内容未被篡改。

1. 校验时间戳：读取请求头`X-Timestamp`中的Unix秒级时间戳，确认该值与商户服务器当前Unix秒级时间的偏差在±300秒以内。
2. 构造待签名字符串：按`timestamp + "." + raw_body`格式拼接字符串，其中`timestamp`为请求头`X-Timestamp`的原始字符串，`raw_body`为未经过JSON解析和重新序列化的HTTP原始请求体字节流，两者之间以单个英文句点`.`连接。
3. 验证签名：使用商户密钥对上述待签名字符串计算HMAC-SHA256摘要，转为十六进制小写字符串后，与请求头`X-Signature`比对。

若签名校验未通过，商户接收端须拒绝该请求，并返回HTTP 401及响应体`{"code":"INVALID_SIGNATURE"}`。

## 响应规范

商户接收端须在5秒超时时间内完成应答，按实际处理结果返回对应的HTTP状态码与响应体。

### 状态码定义

| 处理场景 | HTTP状态码 | 响应体 | 说明 |
|---|---|---|---|
| 处理成功 | `200` | `{"code":"OK"}` | 业务处理成功，或重复`event_id`幂等命中 |
| 参数非法 | `400` | `{"code":"BAD_REQUEST"}` | 请求参数不合法 |
| 签名失败 | `401` | `{"code":"INVALID_SIGNATURE"}` | `X-Signature`签名校验失败 |
| 内部临时故障 | `500` | — | 商户侧发生内部临时故障，触发支付网关重试 |

### 幂等处理

由于回调通知采用异步推送机制且在故障时会触发重试，同一事件可能多次送达。商户系统须以`event_id`作为全局唯一标识判断通知是否已处理。当收到重复的`event_id`时，不再重复修改订单状态，直接返回HTTP 200及`{"code":"OK"}`。

### 重试策略

当商户系统因内部临时故障返回HTTP 500时，支付网关按15秒、60秒、300秒、1800秒的间隔自动重试，最多重试4次。

## 调用示例

以下为订单支付成功场景下的回调请求与成功响应报文，示例中的主机名与路径仅作格式示意。

### 回调请求

```http
POST /api/v1/payment/notify HTTP/1.1
Host: merchant.example.com
Content-Type: application/json; charset=utf-8
X-Timestamp: 1735000120
X-Signature: 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08

{"event_id":"evt_20261223_0001","order_no":"ORD202612230088","status":"PAID","amount_fen":12800,"paid_at":"2026-12-23T08:02:00+08:00"}
```

### 成功响应

```http
HTTP/1.1 200 OK
Content-Type: application/json

{"code":"OK"}
```
