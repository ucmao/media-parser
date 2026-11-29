import json
import random
import re
from urllib.parse import parse_qs, unquote, urlparse

from configs.general_constants import USER_AGENT_M
from configs.logging_config import get_logger
from src.parser_factory import register_parser
from src.parsers.base_parser import BaseParser
from src.utils.hongguo_protocol import (
    resolve_hongguo_playback,
    resolve_hongguo_public_fallback,
    resolve_hongguo_series,
)
from utils.html_video_extractor import HtmlVideoExtractor

logger = get_logger(__name__)

# 官网网页播放器。推广落地页通常只给 30 秒试看 (play_url 里带 &start=0&end=30)。
PLAYER_HOST = "https://hongguoduanju.com"
# 试看链接的特征: 查询串里有 end=<秒数>
PREVIEW_MARK = re.compile(r'[?&]end=\d+')
CONTENT_URL_PATTERN = re.compile(r'"contentUrl"\s*:\s*"(https[^"]+)"')
# 分享页 _ROUTER_DATA 里的 linkParams.schemeParams.video_id 是剧集 id,
# pageData.used_chapter_id 是当前分集 id。
SCHEME_PARAMS_PATTERN = re.compile(r'"schemeParams"\s*:\s*(\{.*?\})', re.DOTALL)
CHAPTER_ID_PATTERN = re.compile(r'"used_chapter_id"\s*:\s*"?(\d+)"?')


@register_parser("番茄小说", "红果短剧", "红果漫剧")
class FanqieParser(BaseParser):
    """番茄小说 / 红果短剧 / 红果漫剧推广页解析器"""

    def __init__(self, real_url):
        super().__init__(real_url)
        self.headers = {
            "content-type": "application/json; charset=UTF-8",
            "User-Agent": random.choice(USER_AGENT_M),
        }
        self.playback_info = None
        self.parsed_data = self._parse_html()

    def _parse_html(self):
        try:
            html = self.fetch_html_content()
            parsed = HtmlVideoExtractor.parse_page(html)
            self._enhance_with_hongguo_protocol(html, parsed)
            return parsed
        except Exception as e:
            logger.error(f"Failed to fetch or parse HTML for {self.real_url}: {e}")
            return {'title': None, 'video_url': None, 'cover_url': None, 'author': None}

    def _enhance_with_hongguo_protocol(self, html, parsed):
        """补全完整分集直链及准确剧名/封面；所有增强链路失败时安全降级到分享页原始结果。"""
        share_video_url = parsed.get('video_url')
        is_preview = bool(share_video_url and PREVIEW_MARK.search(share_video_url))
        needs_video = (not share_video_url) or is_preview
        if not needs_video:
            return

        series_id, chapter_id = self._extract_ids(html, self.real_url)
        if not (series_id or chapter_id):
            if is_preview:
                logger.warning(f"试看链接但没解析出剧集/分集 id: {self.real_url}")
            return

        # 1. 优先尝试纯 Python 红果 App 协议 + 官网 v1_ 公开无加密直链兜底
        episode_index = -1
        if series_id:
            series_info = self._resolve_series(series_id)
            if series_info:
                if series_info.get('title'):
                    parsed['title'] = series_info['title']
                if series_info.get('cover_url') and not parsed.get('cover_url'):
                    parsed['cover_url'] = series_info['cover_url']
                ep_ids = series_info.get('episode_ids') or []
                if chapter_id and chapter_id in ep_ids:
                    episode_index = ep_ids.index(chapter_id)
                elif not chapter_id and ep_ids:
                    chapter_id = ep_ids[0]
                    episode_index = 0

            # 仅当明确匹配到对应分集索引（通常前 3 集有官网公开无加密 MP4）时才走官网 v1_ 兜底，避免分集错乱
            if episode_index >= 0:
                web_fb = self._resolve_public_fallback(series_id, episode_index)
                if web_fb:
                    if web_fb.get('title'):
                        parsed['title'] = web_fb['title']
                    if web_fb.get('cover_url'):
                        parsed['cover_url'] = web_fb['cover_url']
                    if web_fb.get('video_url'):
                        parsed['video_url'] = web_fb['video_url']
                        self.playback_info = web_fb
                        return

        # 2. 尝试签名 App 播放接口（支持全集与漫剧）
        if chapter_id:
            app_pb = self._resolve_app_playback(chapter_id)
            if app_pb and app_pb.get('video_url'):
                self.playback_info = app_pb
                # 未加密直链直接替换；若为 CENC 加密流，仅在没有可播试看流时作为兜底返回，避免前端 <video> 黑屏
                if (not app_pb.get('protected')) or (not share_video_url):
                    parsed['video_url'] = app_pb['video_url']
                    return

        # 3. 兼容旧版官网播放器 ld+json 兜底
        if series_id and chapter_id:
            legacy_url = self._fetch_legacy_player_url(series_id, chapter_id)
            if legacy_url:
                parsed['video_url'] = legacy_url

    def _resolve_series(self, series_id):
        try:
            return resolve_hongguo_series(series_id, session=self.session)
        except Exception as e:
            logger.debug(f"红果剧集详情接口异常(sid={series_id}): {e}")
            return None

    def _resolve_public_fallback(self, series_id, episode_index):
        try:
            return resolve_hongguo_public_fallback(series_id, episode_index, session=self.session)
        except Exception as e:
            logger.debug(f"红果官网 v1_ 公开兜底异常(sid={series_id}, idx={episode_index}): {e}")
            return None

    def _resolve_app_playback(self, chapter_id):
        try:
            return resolve_hongguo_playback(chapter_id, session=self.session)
        except Exception as e:
            logger.debug(f"红果 App 播放接口异常(vid={chapter_id}): {e}")
            return None

    def _fetch_legacy_player_url(self, series_id, chapter_id):
        player_url = f"{PLAYER_HOST}/player/{series_id}/{chapter_id}"
        try:
            page = self.fetch_player_html(player_url)
        except Exception as e:
            logger.warning(f"官网播放器页取不到({player_url}): {e}")
            return None

        match = CONTENT_URL_PATTERN.search(page or '')
        if not match:
            logger.warning(f"官网播放器页没有 contentUrl({player_url})")
            return None
        return HtmlVideoExtractor._clean_url(match.group(1)) or match.group(1).replace(r'\u002F', '/')

    @staticmethod
    def _extract_ids(html, real_url=None):
        """优先从重定向 URL 查询串，再从分享页 _ROUTER_DATA 提取 (剧集 id, 分集 id)。"""
        series_id = None
        chapter_id = None

        if real_url:
            try:
                parsed_url = urlparse(real_url)
                qs = parse_qs(parsed_url.query)

                # 直接参数: video_series_id / series_id / vid / share_toast_vid
                for key in ('video_series_id', 'series_id'):
                    val = (qs.get(key) or [''])[0].strip()
                    if val.isdigit():
                        series_id = val
                        break
                for key in ('vid', 'share_toast_vid', 'item_id'):
                    val = (qs.get(key) or [''])[0].strip()
                    if val.isdigit():
                        chapter_id = val
                        break

                # /player/<series_id>/<chapter_id> 路径形态
                path_match = re.match(r'^/player/(\d{4,30})(?:/(\d{4,30}))?', parsed_url.path or '')
                if path_match:
                    series_id = series_id or path_match.group(1)
                    chapter_id = chapter_id or path_match.group(2)

                # zlink 内嵌的 schemeParams JSON (常见于漫剧/番茄分享链)
                zlink_raw = (qs.get('zlink') or [''])[0]
                if zlink_raw and not (series_id and chapter_id):
                    zlink_qs = parse_qs(urlparse(unquote(zlink_raw)).query)
                    scheme_raw = (zlink_qs.get('schemeParams') or qs.get('schemeParams') or [''])[0]
                    if scheme_raw:
                        try:
                            scheme_obj = json.loads(unquote(scheme_raw))
                            if isinstance(scheme_obj, dict):
                                if not series_id:
                                    cand = str(scheme_obj.get('video_id') or scheme_obj.get('video_series_id') or '').strip()
                                    if cand.isdigit():
                                        series_id = cand
                                if not chapter_id:
                                    cand = str(scheme_obj.get('vid') or scheme_obj.get('share_toast_vid') or '').strip()
                                    if cand.isdigit():
                                        chapter_id = cand
                        except ValueError:
                            pass

                # report_params.content_id 兜底分集 id
                if not chapter_id:
                    rp_raw = (qs.get('report_params') or [''])[0]
                    if rp_raw:
                        try:
                            rp_obj = json.loads(unquote(rp_raw))
                            if isinstance(rp_obj, dict):
                                cand = str(rp_obj.get('content_id') or '').strip()
                                if cand.isdigit():
                                    chapter_id = cand
                        except ValueError:
                            pass
            except Exception as e:
                logger.debug(f"URL 参数提取红果 ID 失败: {e}")

        if html and not (series_id and chapter_id):
            scheme_match = SCHEME_PARAMS_PATTERN.search(html)
            if scheme_match:
                try:
                    scheme_obj = json.loads(scheme_match.group(1))
                    if not series_id:
                        cand = str(scheme_obj.get('video_id') or '').strip()
                        if cand.isdigit():
                            series_id = cand
                    if not chapter_id:
                        cand = str(scheme_obj.get('vid') or '').strip()
                        if cand.isdigit():
                            chapter_id = cand
                except ValueError:
                    logger.warning(f"schemeParams 不是合法 JSON: {scheme_match.group(1)[:80]}")
            if not series_id:
                vid_match = re.search(r'"video_id"\s*:\s*"?(\d+)"?', html)
                if vid_match:
                    series_id = vid_match.group(1)
            if not chapter_id:
                chapter_match = CHAPTER_ID_PATTERN.search(html)
                if chapter_match:
                    chapter_id = chapter_match.group(1)

        return series_id, chapter_id

    def fetch_player_html(self, url):
        resp = self.session.get(url, headers=self.headers, timeout=5)
        resp.raise_for_status()
        return resp.text

    def get_real_video_url(self):
        return self.parsed_data.get('video_url')

    def get_title_content(self):
        return self.parsed_data.get('title') or ""

    def get_cover_photo_url(self):
        return self.parsed_data.get('cover_url') or ""

    def get_author_info(self):
        author_name = self.parsed_data.get('author')
        if author_name:
            return {'nickname': author_name}
        return {}
