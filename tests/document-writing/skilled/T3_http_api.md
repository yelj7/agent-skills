# 订单支付回调接口说明

## 1 接口概述

本文档面向外部商户后端开发工程师，介绍订单支付回调的接入规范。当订单状态发生变化时，支付网关作为调用方向商户业务系统提供的回调地址发起异步HTTPS POST请求。商户业务系统作为接收端实现回调接口，在完成安全校验和业务处理后返回处理结果。

| 项目 | 说明 |
|---|---|
| 接口名称 | 支付网关异步回调通知接口（Order Notify API） |
| 调用方向 | 支付网关服务端发起请求，商户业务系统接收并响应 |
| 通信协议 | HTTPS |
| 请求方法 | POST |
| 请求编码格式 | `Content-Type: application/json; charset=utf-8` |
| 超时时间 | 5秒 |

## 2 请求格式

回调请求由HTTP请求头和UTF-8编码的JSON请求体组成。

### 2.1 请求头

回调请求均携带以下必填HTTP请求头。

| 请求头 | 说明 |
|---|---|
| `Content-Type` | 固定为`application/json; charset=utf-8` |
| `X-Timestamp` | Unix秒级时间戳，允许与商户业务系统当前时间偏差在±300秒内 |
| `X-Signature` | 使用商户密钥计算的HMAC-SHA256签名，编码为十六进制小写字符串 |

### 2.2 请求体

请求体各字段定义如下表所示。

| 字段名 | 类型 | 必填 | 约束 | 说明 |
|---|---|---|---|---|
| `event_id` | string | 是 | 最长64字符 | 全局唯一事件号，用于幂等去重 |
| `order_no` | string | 是 | 最长32字符 | 商户订单号 |
| `status` | string | 是 | 枚举：`PAID`、`REFUNDED`、`CLOSED` | 订单状态，分别表示已支付、已退款、已关闭 |
| `amount_fen` | integer | 是 | >=1 | 实付金额，单位为分 |
| `paid_at` | string | 否 | RFC3339时间戳 | 支付时间，仅在`status`为`PAID`时返回 |

## 3 安全校验

商户业务系统收到回调请求后，应先完成时间戳校验和签名校验，确认请求来源合法后再执行参数解析和业务处理。

### 3.1 时间戳校验

商户业务系统需读取请求头`X-Timestamp`中的Unix秒级时间戳，计算其与本地当前Unix秒级时间戳的差值。允许的时间偏差范围为±300秒，超出该范围的请求应予以拒绝，以防范过期请求被重放。

### 3.2 签名校验

签名采用HMAC-SHA256算法，使用商户密钥对以下拼接字符串计算摘要，并将结果转换为十六进制小写字符串：

```text
timestamp + "." + raw_body
```

其中，`timestamp`为请求头`X-Timestamp`的原始字符串值，`raw_body`为接收到的UTF-8原始请求体，两者之间以英文句点`.`连接。计算签名时必须直接使用未经改动的原始请求体，不可先解析为JSON对象再重新序列化，以免字段顺序或空白字符变化导致验签失败。

将本地计算得到的十六进制小写签名值与请求头`X-Signature`比对。若两者不一致，商户业务系统应直接返回HTTP 401及`{"code":"INVALID_SIGNATURE"}`，终止后续业务处理。

## 4 响应要求

商户业务系统须在5秒超时时间内完成处理并返回HTTP响应，避免在回调接口中同步执行耗时操作。不同处理结果对应的HTTP状态码与响应体要求如下。

| 处理场景 | HTTP状态码 | 响应体 |
|---|---|---|
| 处理成功或重复`event_id`幂等命中 | `200` | `{"code":"OK"}` |
| 签名校验失败 | `401` | `{"code":"INVALID_SIGNATURE"}` |
| 请求参数非法 | `400` | `{"code":"BAD_REQUEST"}` |
| 商户内部临时故障 | `500` | — |

返回JSON响应体时，响应头应包含`Content-Type: application/json`。当请求体缺少必填字段、字段类型不符、字符串长度超限或字段取值违反第2.2节约束时，商户业务系统应返回HTTP 400及`{"code":"BAD_REQUEST"}`。

## 5 重试机制

当商户业务系统发生内部临时故障并返回HTTP 500时，支付网关将按15秒、60秒、300秒、1800秒依次发起重试，最多重试4次。由于重试过程中同一订单事件可能被重复投递，商户业务系统需结合第6节的幂等机制处理重复通知。

## 6 幂等处理

每条回调通知均携带全局唯一的`event_id`，最长64字符，用于标识单次通知事件。商户业务系统在执行订单状态更新前，应以`event_id`作为去重键检查该事件是否已处理。若检测到重复的`event_id`，应跳过重复的业务操作，并直接返回HTTP 200及`{"code":"OK"}`，告知支付网关该事件已成功接收。

## 7 报文示例

以下以商户回调地址`https://merchant.example.com/api/v1/payment/notify`收到已支付通知为例，展示回调请求、待签名字符串和典型响应。

### 7.1 请求示例

```http
POST /api/v1/payment/notify HTTP/1.1
Host: merchant.example.com
Content-Type: application/json; charset=utf-8
X-Timestamp: 1735000120
X-Signature: 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08

{"event_id":"evt_20261223_0001","order_no":"ORD202612230088","status":"PAID","amount_fen":12800,"paid_at":"2026-12-23T08:02:00+08:00"}
```

上述请求对应的待签名字符串`timestamp + "." + raw_body`如下：

```text
1735000120.{"event_id":"evt_20261223_0001","order_no":"ORD202612230088","status":"PAID","amount_fen":12800,"paid_at":"2026-12-23T08:02:00+08:00"}
```

### 7.2 响应示例

处理成功或重复`event_id`幂等命中时的响应如下：

```http
HTTP/1.1 200 OK
Content-Type: application/json

{"code":"OK"}
```

签名校验失败时的响应如下：

```http
HTTP/1.1 401 Unauthorized
Content-Type: application/json

{"code":"INVALID_SIGNATURE"}
```

请求参数非法时的响应如下：

```http
HTTP/1.1 400 Bad Request
Content-Type: application/json

{"code":"BAD_REQUEST"}
```
