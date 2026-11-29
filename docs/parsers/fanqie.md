# 番茄小说 / 红果短剧 / 红果漫剧逆向解析指南

本篇详细记录 **番茄小说**、**红果短剧**与**红果漫剧**推广落地页的逆向提取方案及 Referer 防盗链注意事项。

---

## 1. 平台特征与支持能力

* **支持平台标识**：`番茄小说` / `红果短剧` / `红果漫剧`
* **支持媒体类型**：高清视频 (MP4) / 剧集封面 / 剧集标题
* **常见链接形态**：
  * 红果短剧分享链：`https://novelquickapp.com/s/CjmIWyUZWHw/` / `https://novelquickapp.com/s/xCkhRnNOiTc/`
  * 红果短剧官网直链：`https://hongguoduanju.com/detail?series_id=...` / `https://hongguoduanju.com/player/...`
  * 番茄小说：`https://changdunovel.com/t/byybBzZfKbg/`
  * 红果漫剧：`https://kylin.hainanyuyue.com/s/bR1qzzEd1A0/` / `https://hainanyuyue.com/`
* **Cookie 依赖**：无需 Cookie

---

## 2. 核心逆向流程

1. **重定向追踪**：短链 302 重定向至字节跳动 `video-animation-share` 推广落地页 (`/ug/pages/video-animation-share?...`)。
2. **提取 HTML 内嵌 JSON 结构**：
   * 页面脚本中包含 `window._ROUTER_DATA` 结构化对象；
   * 从 `loaderData['video-animation-share_page']['pageData']['series_data']` 提取 `title` 与 `play_url`；
   * 备选兜底：解析 HTML `<meta property="og:url">` 与 `<meta property="og:image">`。

---

## 3. ⚠️ 重要发现：CDN Referer 防盗链机制

字节跳动短剧 CDN 域名（`qznovel.com` / `fqnovel.com` / `qznovelvod.com`）开启了严格的 **Referer 防盗链校验**。

### 表现与排查结论
* **带第三方 Referer 访问**（如从第三方网页直接点击链接）：CDN 返回 **HTTP 403 Forbidden**，导致浏览器/播放器显示“无法播放”。
* **无 Referer 访问 (No Referer)**：CDN 返回 **HTTP 200 OK**，视频可 100% 正常播放与下载。

### 客户端/前端接入注意事项
前端在渲染或提供视频播放/下载链接时，需确保剥离 Referer Header：
```html
<!-- 全局 Head 禁用 Referer 发送 -->
<meta name="referrer" content="no-referrer">

<!-- 或在 video 标签显式声明 referrerpolicy -->
<video src="parsed_video_url" referrerpolicy="no-referrer" controls></video>
```

---

## 4. 推广落地页只给 30 秒试看处理机制

### 现象与原理
* 推广落地页中 `series_data.play_url` 携带 `&start=0&end=30`，且 CDN 上的实体切片本身仅 30 秒（约 1.85 MB）。
* 鉴权签名覆盖整个 Query 参数，修改 `end`、删除参数或追加 `&full=1` 均会导致 CDN 返回 **HTTP 403**。

### 完整分集置换方案（纯 Python 匿名协议 + 官网 `v1_` 兜底）
当检测到分享页无播放链接或 `play_url` 包含试看标识（`[?&]end=\d+`）时，通过以下三级链路获取完整分集与准确剧名：
1. **ID 提取**：优先从重定向后的 URL 查询串提取 `video_series_id` / `series_id` / `vid`（兼容 `zlink` 内嵌 `schemeParams` JSON 与 `report_params.content_id`），再兜底提取 HTML `window._ROUTER_DATA`。
2. **纯 Python 红果匿名协议 (`src/utils/hongguo_protocol.py`) + 官网 `v1_` 无加密直链**：
   * 使用进程/本地文件缓存的匿名设备身份（`data/hongguo_device.json`，无需用户 Cookie）签名调用 `POST /novel/player/video_detail/v1/`，获取剧集有序分集列表并精确定位当前 `vid` 的分集索引；
   * 请求 `https://hongguoduanju.com/detail?series_id=<剧集 ID>` 获取准确剧名、封面及 `v1_...` 混淆分集令牌，再调用 `POST https://hongguoduanju.com/api/video/protected/fallback-play-info` 换取**未加密、可直接播放的完整分集 MP4 直链**。
3. **签名 App 播放接口与旧官网兜底**：
   * 若官网未收录或无未加密直链，则调用签名 `POST /novel/player/video_model/v1/` 获取最高清晰度播放流（含 `spade_a` 密钥本地派生）；为避免前端 `<video>` 直接播放 CENC 加密流黑屏，仅在返回未加密流或分享页无试看流时替换。
   * 全部失败时自动降级沿用分享页原有链接，严禁跨集错配。

---

## 5. 全集能力边界与 CENC 加密流说明（FFmpeg 解密）

底层纯 Python 模块 `src/utils/hongguo_protocol.py` 已经具备**全集（第 1 集至最后一集，含红果短剧与漫剧）**的取址和本地解密密钥派生能力：

| 场景 | 返回形式 | 说明 |
| :--- | :--- | :--- |
| **官网收录且前 3 集** | 未加密完整 MP4 直链 | `FanqieParser` 直接通过官网 `v1_` 公开兜底返回，前端 `<video>` 无需任何解密即可播放 |
| **第 4 集以后 / 官网未收录剧集** | CENC-AES-CTR 加密流 + `content_key` | App 接口返回的 1080P 流带 `cenc-aes-ctr` 加密，浏览器 `<video>` 无法直接解码；因此 Web API 默认降级保留分享页可播流，但 `parser.playback_info` 及底层模块已提供完整加密流地址与派生后的 32 位十六进制 `content_key` |

### 二次开发 / 配合 FFmpeg 解密全集示例

如需在离线下载或自建流媒体代理中解密任意一集，可直接调用 `src/utils/hongguo_protocol.py` 获取 `episode_ids`、`video_url` 与 `content_key`，再通过 FFmpeg 零转码（`-c copy`）解密输出标准 MP4：

```bash
ffmpeg -decryption_key <content_key> -i "<video_url>" -c copy output.mp4
```

> 注：本项目定位为轻量级无状态直链解析服务，默认容器镜像不包含 FFmpeg 也不做服务端流代理，因此 Web API 仅对未加密直链直接输出完整分集。
