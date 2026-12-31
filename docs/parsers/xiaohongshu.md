# 小红书 (Xiaohongshu) 逆向解析指南

本篇详细记录小红书平台图文笔记、视频笔记与 LivePhoto 的完整逆向提取方案及反爬对抗经验。

---

## 1. 平台特征与支持能力

* **平台标识**：`小红书`
* **支持媒体类型**：
  * 高清图文图集 (保留来源分辨率)
  * 实况照片 (LivePhoto 动态视频流)
  * 视频笔记 (优先提取 mediaV2 无水印/高清 Master MP4 流)
  * 笔记正文与作者信息
  * 笔记封面 (自动从 cover 或首图提取，经由去水印清洗)
* **常见链接形态**：
  * 短链接：`http://xhslink.com/o/xxxx`、`http://xhslink.com/a/xxxx` 或 `https://r.rednote.com/o/xxxx`
  * 网页发现长链：`https://www.xiaohongshu.com/discovery/item/6a8fbccc000000002a03825a`
  * 网页探索长链：`https://www.xiaohongshu.com/explore/6a8fbccc000000002a03825a`
* **Cookie 依赖**：
  * **建议配置**：小红书针对高频/服务器 IP 匿名抓取会频繁发起风控并 302 重定向至 `/login` 登录页。
  * **配置方式**：在 `.env` 或 Docker 环境中配置 `XIAOHONGSHU_COOKIE="a1=...; webId=...; web_session=..."`。
  * **核心字段**：仅需包含设备凭据 `a1`、访客 `webId` 或登录凭证 `web_session`。配置后解析成功率可达 99%+。

---

## 2. 核心逆向方案 (SSR HTML 状态注入 + 双 UA 自适应回退)

小红书 Web/H5 页面采用 Nuxt / Vue SSR 服务端渲染。页面加载时，首屏所有笔记详情、高清媒体流及作者信息均已经内嵌在 HTML 的 `window.__INITIAL_STATE__` 变量中。

### 2.1 请求配置与 URL 参数保留
* **请求方式**：`GET` 目标解析长链接
* **关键查询参数保留**：短链 302 重定向后必须保留 `xsec_token`、`xsec_source`、`source`、`xhsshare`、`app_platform` 等核心参数（在 [utils/web_fetcher.py](file:///Users/leo/Projects/media-parser/utils/web_fetcher.py) 的 `UrlParser.extract_video_address` 中维护），缺少来源签名参数会导致服务端返回 404 或拦截。
* **双 UA 自适应机制**：
  * **App 端分享短链**（含 `app_platform=android` 等）：优先使用 **Mobile User-Agent** 访问以获取移动端 H5 页面。
  * **PC 桌面端长链**（含 `source=webshare` 等）：优先使用 **PC User-Agent** 访问。
  * **自动回退**：若首选 UA 遭遇 302/404 或拦截，解析器自动切换为备用 UA 再次发起请求。

### 2.2 正则状态提取与 JS 表达式兼容清洗
```python
import re, json

# 1. 正则匹配 window.__INITIAL_STATE__
pattern = re.compile(r'window\.__INITIAL_STATE__\s*=\s*(\{.*?\})</script>', re.DOTALL)
match = pattern.search(html_content) or re.search(r'window\.__INITIAL_STATE__\s*=\s*(\{.*\})', html_content, re.DOTALL)

if match:
    json_str = match.group(1)
    # 清洗非标准 JSON 的 JavaScript 表达式 (如 undefined, new Map, new Set, new Date)
    json_str = re.sub(r'\bundefined\b', 'null', json_str)
    json_str = re.sub(r'new\s+Map\s*\([^)]*\)', '{}', json_str)
    json_str = re.sub(r'new\s+Set\s*\([^)]*\)', '[]', json_str)
    json_str = re.sub(r'new\s+Date\s*\([^)]*\)', 'null', json_str)
    
    full_data = json.loads(json_str)

    # 2. 兼容 PC 桌面端数据结构
    first_note_id = full_data.get('note', {}).get('firstNoteId')
    if first_note_id:
        note_data = full_data['note']['noteDetailMap'].get(first_note_id, {}).get('note', {})

    # 3. 兼容移动端 H5 数据结构
    if not note_data:
        note_data = full_data.get('noteData', {}).get('data', {}).get('noteData', {})
```

---

## 3. 字段提取、去水印与 LivePhoto 解析

### 3.1 视频笔记无水印提取
解析器通过分级策略提取视频无水印直链（由高到低降级）：
1. **优先解析 `consumer.originVideoKey`（作者原始上传无水印原画 Key）**：
   * 提取 `note_data.video.consumer.originVideoKey`（或 `origin_video_key`）；
   * 拼装为无水印直链地址：`https://sns-video-bd.xhscdn.com/{originVideoKey}`。
2. **优先解析 `mediaV2`（screencast 投屏无水印流）**：
   * 提取 `note_data.video.mediaV2`（反序列化 JSON 字符串），优先获取 `opaque1.hd_screencast_stream`（原画/高清无水印）或 `default_screencast_stream`，亦会尝试解析 `mediaV2` 内部的 `consumer.originVideoKey`。
3. **多码率流选择与水印过滤（`stream`）**：
   * 遍历 `h264`, `h265`, `av1` 码率列表；
   * **无水印候选流**：优先选择 `streamType` 为 `258` 或 `301`，或 `streamDesc` 包含 `X264_MP4` 的音视频流（排除 `streamType` 259/309 等小程序带水印流）。
4. **Protocol 规范化**：
   * 统一调用 `_ensure_https` 修正 `\\u002F` 转义字符并将 `http://` 提升为 `https://`。

### 3.2 图文原图去水印与 LivePhoto 提取
* **原图去水印清洗（`_clean_image_url`）**：
  * 从图片对象中提取 `fileId`（或从 CDN 链接中通过正则匹配提取 32 位 MD5/Hash ID）；
  * 使用 `https://sns-img-qc.xhscdn.com/{fileId}` 获取图片，格式由 CDN 决定。网页预览加载失败时再尝试 1920 宽的 JPG，复制和下载仍使用原链接；
  * 去除样式后缀（如 `!h5_1080jpg`）及带水印的拼接参数，提升跨平台兼容性。
* **实况照片 (LivePhoto)**：
  * 检查 `image.get('livePhoto') == True`，若为真，则提取 `image.stream.h264[0].masterUrl` 作为关联动态视频流，并通过 `_ensure_https` 补全协议。

### 3.3 封面与作者提取
* **封面**：提取 `note_data.cover` 或 `imageList[0]`，并通过 `_clean_image_url` 转换为不限制宽度的图片直链。
* **作者**：兼容读取 `user.nickname` / `user.nickName` 及 `user.userId` / `user.avatar`。

---

## 4. 常见踩坑与反爬对抗 (Gotchas)

1. **App 分享短链在 PC UA 下重定向到 `/explore?undertake_note_error=该内容暂时无法查看` (错误码 -510001)**：
   * *原因*：小红书服务端对 App 端生成的分享链接（带有 `app_platform=android&xsec_source=app_share` 等参数）进行设备特征校验，PC UA 访问会被判定为非移动环境并重定向到探索页。
   * *解法*：在 [src/parsers/xiaohongshu_parser.py](file:///Users/leo/Projects/media-parser/src/parsers/xiaohongshu_parser.py) 中启用双 UA 自动降级重试机制，对 App 分享链接自动采用移动端 User-Agent 请求，无需 Cookie 即可获取完整 H5 状态树。
2. **视频水印与分辨率模糊问题**：
   * *原因*：默认 `h264` 列表中的首个元素（如 `streamType` 259 MINI_APP）为带平台 Logo 水印的小程序低清流。
   * *解法*：优先解包 `mediaV2` 投屏流，或按 `streamType` 智能过滤 259/309 流，获取纯净高清视频。
3. **缺少 `xsec_source` 导致 H5 页面返回 404/安全校验**：
   * *原因*：在 URL 清洗阶段若仅保留 `xsec_token` 而丢弃了 `xsec_source`，移动端 H5 接口会因缺少渠道来源标识而拒绝渲染笔记数据。
   * *解法*：在 [utils/web_fetcher.py](file:///Users/leo/Projects/media-parser/utils/web_fetcher.py) 的 `UrlParser.extract_video_address` 中完整保留 `xsec_token`, `xsec_source`, `source`, `xhsshare`, `app_platform` 等核心参数。
4. **前端 SSR 状态注水包含原生 JavaScript 表达式破坏标准 JSON**：
   * *原因*：小红书近期前端升级，在 `window.__INITIAL_STATE__` 中引入了 `new Map([])`、`new Set(...)`、`new Date(...)` 以及孤立的 `undefined`，导致直接调用 `json.loads` 时抛出 `JSONDecodeError`。
   * *解法*：在反序列化之前，先通过正则清洗将 `undefined` 替换为 `null`、`new Map(...)` 替换为 `{}`、`new Set(...)` 替换为 `[]`、`new Date(...)` 替换为 `null`。
5. **缺少 `xsec_token` 触发平台 404 风控拦截 (错误码 300031)**：
   * *原因*：直接截断的笔记 URL 或部分旧短链若未包含 `xsec_token`，小红书安全网关会强制重定向至 `/404/sec_...`（“当前笔记暂时无法浏览”）。
   * *解法*：分享链接必须保留完整的 `xsec_token` 签名；重定向提取器完整保留来源签名参数。
   * *错误码*：命中 `/404/sec_*`、`xhs_sec_server` 或 `error_code=300031` 时返回 `XIAOHONGSHU_COOKIE_REQUIRED`（会触发代理换 IP 重试），不再误报为 `MEDIA_DELETED_OR_PRIVATE`；实测携带 `xsec_token` 的公开笔记在被风控的出口 IP 上同样会落到该页。
6. **已删除 / 私密笔记识别与错误码精准透传 (`MEDIA_DELETED_OR_PRIVATE`)**：
   * 当笔记被作者删除或设置为私密不可见时，小红书会返回 `404?source=note&noteId=...` 或 SSR 数据中 `noteDetailMap[firstNoteId]['note']` 为 `{}`。
   * API 层优先透传解析器的 `terminal_error`（状态码 `MEDIA_DELETED_OR_PRIVATE`），避免将已删除作品误报为 `XIAOHONGSHU_COOKIE_REQUIRED`。

---

## 5. 测试与验证

* **真实样本验证**：
  ```bash
  python tests/manual_verify_parsers.py --platform 小红书
  ```
* **单元测试**：
  ```bash
  python -m unittest tests/test_xiaohongshu_parser.py
  ```
