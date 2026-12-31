import unittest
from unittest.mock import Mock, patch

import requests

from utils.web_fetcher import UrlParser, WebFetcher


class UrlParserTest(unittest.TestCase):
    def test_extracts_url_from_share_text(self):
        text = "复制打开应用 https://v.douyin.com/abc123/ 查看作品"
        self.assertEqual(UrlParser.get_url(text), "https://v.douyin.com/abc123/")

    def test_extracts_and_cleans_douyin_passcode_numeric_suffix(self):
        text = "7.46 复制打开抖音 https://v.douyin.com/TkRst--_MmU/3.05"
        self.assertEqual(UrlParser.get_url(text), "https://v.douyin.com/TkRst--_MmU/")

    def test_extracts_first_url_when_glued_together(self):
        text = "https://weixin.qq.com/sph/AUIdAnYCUMhttps://weixin.qq.com/sph/AH81IDXvsU"
        self.assertEqual(UrlParser.get_url(text), "https://weixin.qq.com/sph/AUIdAnYCUM")

    def test_get_url_handles_non_string_values(self):
        for value in (None, 1, {}, []):
            with self.subTest(value=value):
                self.assertIsNone(UrlParser.get_url(value))

    def test_preserves_only_platform_specific_query_parameters(self):
        cases = [
            ("https://www.goofish.com/item?itemId=834469366646&noise=x", "https://www.goofish.com/item?itemId=834469366646"),
            ("https://haokan.baidu.com/v?vid=11&noise=x", "https://haokan.baidu.com/v?vid=11"),
            ("https://isee.weishi.qq.com/ws/app-pages/share/index.html?id=22&noise=x", "https://isee.weishi.qq.com/ws/app-pages/share/index.html?id=22"),
            ("https://www.xiaohongshu.com/explore/33?xsec_token=token&noise=x", "https://www.xiaohongshu.com/explore/33?xsec_token=token"),
            ("https://www.douyin.com/?modal_id=44&noise=x", "https://www.douyin.com?modal_id=44"),
            ("https://www.iesdouyin.com/share/video/123/?ep_id=555&noise=x", "https://www.iesdouyin.com/share/video/123?ep_id=555"),
            ("https://www.douyin.com/lvdetail/7677129845654061595?noise=x", "https://www.douyin.com/lvdetail/7677129845654061595"),
            ("https://kg.qq.com/node/play?s=66&noise=x", "https://kg.qq.com/node/play?s=66"),
            ("https://izuiyou.com/post/detail?pid=77&noise=x", "https://izuiyou.com/post/detail?pid=77"),
            ("https://weixin.qq.com/sph/AzGrUgqzFv?noise=x", "https://weixin.qq.com/sph/AzGrUgqzFv"),
            (
                "https://klingai-share.kuaishou.com/h5-app/share?creative_id=123&work_id=123&creative_type=WORK&noise=x",
                "https://klingai-share.kuaishou.com/h5-app/share?creative_id=123&work_id=123&creative_type=WORK",
            ),
            (
                "https://w13.soulsmile.cn/activity/#/web/topic/detail?postIdEcpt=post&sign=signature&signVersion=0.0.1&noise=x",
                "https://w13.soulsmile.cn/activity#/web/topic/detail?postIdEcpt=post&sign=signature&signVersion=0.0.1",
            ),
            (
                "https://music.douyin.com/qishui/share/ugc_video?ugc_video_id=123&noise=x",
                "https://music.douyin.com/qishui/share/ugc_video?ugc_video_id=123",
            ),
            (
                "https://i2.y.qq.com/n3/other/pages/details/mv.html?vid=012XViNT0znYUR&noise=x",
                "https://i2.y.qq.com/n3/other/pages/details/mv.html?vid=012XViNT0znYUR",
            ),
            (
                "https://fn.music.163.com/g/mlog/mlog-mobile/landing/mlog?id=a123&type=2&userid=456&noise=x",
                "https://fn.music.163.com/g/mlog/mlog-mobile/landing/mlog?id=a123&userid=456&type=2",
            ),
            (
                "https://music.163.com/#/song?id=3383347615&noise=x",
                "https://music.163.com/song?id=3383347615",
            ),
            ("https://pd.qq.com/s/code?b=2&noise=x", "https://pd.qq.com/s/code?b=2"),
            ("https://video.weibo.com/show?fid=1034:123&noise=x", "https://video.weibo.com/show?fid=1034%3A123"),
            (
                "https://lv.ulikecam.com/activity/lv/sharevideo?template_id=123&item_type=0&noise=x",
                "https://lv.ulikecam.com/activity/lv/sharevideo?template_id=123&item_type=0",
            ),
            (
                "https://channels.weixin.qq.com/finder-preview/pages/sph?id=AzGrUgqzFv&noise=x",
                "https://channels.weixin.qq.com/finder-preview/pages/sph?id=AzGrUgqzFv",
            ),
            (
                "https://pages.quark.cn/r/ai-studio-mobile/external-share?shareId=abc&authorId=author&channel_from=ucpro&noise=x",
                "https://pages.quark.cn/r/ai-studio-mobile/external-share?shareId=abc&authorId=author&channel_from=ucpro",
            ),
            (
                "https://activity.qianwen.com/r/ai-studio-mobile/qwen-external-share?shareId=abc&authorId=author&channel_from=qwen&noise=x",
                "https://activity.qianwen.com/r/ai-studio-mobile/qwen-external-share?shareId=abc&authorId=author&channel_from=qwen",
            ),
            (
                "https://yuanbao.tencent.com/bot/app/share/beautifulPhotos/share-id?userId=user-id&noise=x",
                "https://yuanbao.tencent.com/bot/app/share/beautifulPhotos/share-id?userId=user-id",
            ),
            (
                "https://mobile.yangkeduo.com/goods.html?goods_id=123&review_id=456&noise=x",
                "https://mobile.yangkeduo.com/goods.html?goods_id=123&review_id=456",
            ),
            (
                "https://mobile.yangkeduo.com/fyxmkief.html?feed_id=789&noise=x",
                "https://mobile.yangkeduo.com/fyxmkief.html?feed_id=789",
            ),
        ]
        for original, expected in cases:
            with self.subTest(original=original):
                self.assertEqual(UrlParser.extract_video_address(original), expected)

    def test_get_video_id_supports_query_path_and_html_suffix(self):
        cases = [
            ("https://www.doubao.com/video-sharing?video_id=video-id", "video-id"),
            ("https://klingai-share.kuaishou.com/h5-app/share?creative_id=123", "123"),
            ("https://w13.soulsmile.cn/activity#/web/topic/detail?postIdEcpt=post", "post"),
            ("https://music.douyin.com/qishui/share/ugc_video?ugc_video_id=123", "123"),
            ("https://www.douyin.com/lvdetail/7677129845654061595", "7677129845654061595"),
            ("https://www.iesdouyin.com/share/video/999?ep_id=7677129845654061595", "7677129845654061595"),
            ("https://lv.ulikecam.com/activity/lv/sharevideo?template_id=123", "123"),
            ("https://www.bilibili.com/video/BV123", "BV123"),
            ("https://www.pearvideo.com/video_123.html", "video_123"),
            ("https://mobile.yangkeduo.com/fyxmkief.html?feed_id=6960355310530660128", "6960355310530660128"),
            ("https://mobile.yangkeduo.com/goods.html?goods_id=935025706654", "935025706654"),
            ("https://mobile.yangkeduo.com/goods.html?ps=X1JcF4pgqU", "X1JcF4pgqU"),
        ]
        for url, expected in cases:
            with self.subTest(url=url):
                self.assertEqual(UrlParser.get_video_id(url), expected)

    def test_converts_only_http_urls(self):
        self.assertEqual(UrlParser.convert_to_https("http://example.com/a"), "https://example.com/a")
        self.assertEqual(UrlParser.convert_to_https("https://example.com/a"), "https://example.com/a")
        self.assertIsNone(UrlParser.convert_to_https(None))

    def test_recognizes_kuaishou_random_mobile_subdomains(self):
        self.assertEqual(
            UrlParser.get_platform("https://random-value.m.chenzhongtech.com/fw/photo/123"),
            "快手",
        )

    def test_rejects_domains_that_only_resemble_kuaishou_mobile_subdomains(self):
        unsupported_urls = [
            "https://random-value.m.chenzhongtech.com.evil.example/fw/photo/123",
            "https://random-valuem.chenzhongtech.com/fw/photo/123",
            "https://fakechenzhongtech.com/fw/photo/123",
        ]
        for url in unsupported_urls:
            with self.subTest(url=url):
                self.assertIsNone(UrlParser.get_platform(url))

    def test_recognizes_wechat_channels_domains(self):
        self.assertEqual(UrlParser.get_platform("https://weixin.qq.com/sph/AzGrUgqzFv"), "视频号")
        self.assertEqual(
            UrlParser.get_platform("https://channels.weixin.qq.com/finder-preview/pages/sph?id=abc"),
            "视频号",
        )
        self.assertEqual(
            UrlParser.get_platform("https://finder.video.qq.com/251/20302/stodownload?encfilekey=abc"),
            "视频号",
        )

    def test_recognizes_supplemented_domain_variants(self):
        cases = [
            ("https://sv.baidu.com/videoui/page/videoland?context=abc", "好看视频"),
            ("https://baijiahao.baidu.com/s?id=123", "好看视频"),
            ("https://m.baidu.com/sf/v_search?pd=video", "好看视频"),
            ("https://mbd.baidu.com/newspage/data/videolanding?nid=123", "好看视频"),
            ("https://m.douyin.com/share/video/7685345542323834441", "抖音"),
            ("https://m.toutiao.com/is/669xD9UIQfI/", "今日头条"),
            ("https://www.toutiao.com/video/123/", "今日头条"),
            ("https://qianwen.my.cn/share/chat/e16bbf94a34d4b88acd7ed1214f", "通义千问"),
            ("https://pages.tongyi.com/r/share?shareId=123", "通义千问"),
            ("https://xyq.jianying.com/s/abc", "小云雀AI"),
            ("https://jimeng.ai/mproject/123", "即梦AI"),
            ("https://www.capcut.com/template/123", "剪映"),
            ("https://yb.tencent.com/s/share-id", "腾讯元宝"),
            ("https://yuanbao.tencent.com/bot/app/share/loadingVideo/share-id", "腾讯元宝"),
        ]
        for url, expected_platform in cases:
            with self.subTest(url=url):
                self.assertEqual(UrlParser.get_platform(url), expected_platform)

    def test_recognizes_kling_share_domain(self):
        self.assertEqual(
            UrlParser.get_platform("https://klingai-share.kuaishou.com/h5-app/share?creative_id=123"),
            "可灵AI",
        )

    def test_recognizes_hailuo_domains(self):
        self.assertEqual(
            UrlParser.get_platform("https://hailuoai.com/share/ai-video/enbrdg0JlAen?source-scene=shared"),
            "海螺AI",
        )
        self.assertEqual(
            UrlParser.get_platform("https://hailuoai.video/share/ai-video/RkDkwWYZQRby"),
            "海螺AI",
        )

    def test_recognizes_soul_share_domain(self):
        self.assertEqual(UrlParser.get_platform("https://w13.soulsmile.cn/activity/"), "Soul")

    def test_recognizes_qishui_music_domains(self):
        self.assertEqual(UrlParser.get_platform("https://qishui.douyin.com/s/code/"), "汽水音乐")
        self.assertEqual(UrlParser.get_platform("https://music.douyin.com/track/123"), "汽水音乐")

    def test_recognizes_qqmusic_domains(self):
        self.assertEqual(UrlParser.get_platform("https://c6.y.qq.com/base/fcgi-bin/u?__=abc"), "QQ音乐")
        self.assertEqual(UrlParser.get_platform("https://i2.y.qq.com/n3/other/pages/details/mv.html?vid=abc"), "QQ音乐")
        self.assertEqual(UrlParser.get_platform("https://y.qq.com/n/ryqq/mv/abc"), "QQ音乐")

    def test_recognizes_netease_music_domains(self):
        self.assertEqual(UrlParser.get_platform("https://163cn.tv/abc123"), "网易云音乐")
        self.assertEqual(UrlParser.get_platform("https://music.163.com/song?id=1"), "网易云音乐")
        self.assertEqual(UrlParser.get_platform("https://fn.music.163.com/g/mlog/x"), "网易云音乐")

    def test_recognizes_kugou_music_domains(self):
        self.assertEqual(UrlParser.get_platform("https://t1.kugou.com/c/abc"), "酷狗音乐")
        self.assertEqual(UrlParser.get_platform("https://m.kugou.com/mv/?hash=abc"), "酷狗音乐")
        self.assertEqual(UrlParser.get_platform("https://m3ws.kugou.com/mv/?hash=abc"), "酷狗音乐")

    def test_recognizes_peiyinxiu_domains(self):
        self.assertEqual(UrlParser.get_platform("https://www.peiyinxiu.com/m/535482401"), "配音秀")

    def test_recognizes_pinecone_moment_domains(self):
        self.assertEqual(UrlParser.get_platform("https://m.pineconemoment.com/o/4buqAENzZFE"), "松果时刻")

    def test_extracts_kugou_mv_hash_as_video_id(self):
        self.assertEqual(
            UrlParser.get_video_id("https://m.kugou.com/mv/?hash=48da1fe5cbe4f8774f73160042377b1e"),
            "48da1fe5cbe4f8774f73160042377b1e",
        )
        self.assertEqual(
            UrlParser.get_video_id("https://www.kugou.com/mvweb/html/mv_48da1fe5cbe4f8774f73160042377b1e.html"),
            "48da1fe5cbe4f8774f73160042377b1e",
        )

    def test_recognizes_xigua_video_on_iesdouyin_domain(self):
        self.assertEqual(
            UrlParser.get_platform("https://www.iesdouyin.com/xg/video/7676450021063735414/"),
            "西瓜视频",
        )

    def test_recognizes_tencent_channel_domain(self):
        self.assertEqual(UrlParser.get_platform("https://pd.qq.com/s/code?b=2"), "腾讯频道")

    def test_recognizes_weibo_video_domain(self):
        self.assertEqual(UrlParser.get_platform("https://video.weibo.com/show?fid=1034:5336275486703690"), "微博")

    def test_recognizes_jianying_share_domain(self):
        self.assertEqual(UrlParser.get_platform("https://lv.ulikecam.com/activity/lv/sharevideo"), "剪映")

    def test_recognizes_quark_ai_share_domain(self):
        self.assertEqual(
            UrlParser.get_platform("https://pages.quark.cn/r/ai-studio-mobile/external-share?shareId=abc"),
            "夸克AI",
        )
        self.assertEqual(
            UrlParser.get_platform("https://act.quark.cn/apps/sharepages/routes/share?share_id=abc"),
            "夸克AI",
        )

    def test_recognizes_pinduoduo_domains(self):
        for domain in [
            "https://mobile.yangkeduo.com/goods.html?ps=123",
            "https://yangkeduo.com/goods.html?goods_id=123",
            "https://pinduoduo.com/goods.html?goods_id=123",
            "https://www.pinduoduo.com/goods.html?goods_id=123",
            "https://mobile.pinduoduo.com/goods.html?goods_id=123",
        ]:
            with self.subTest(domain=domain):
                self.assertEqual(UrlParser.get_platform(domain), "拼多多")

    def test_recognizes_dewu_domains(self):
        for domain in [
            "https://dw4.co/t/A/HmV2eJqiU",
            "https://dewu.com/explore",
            "https://m.dewu.com/rn-activity/community-share?trendId=123",
            "https://poizon.com/post/456",
            "https://sub.dewu.com/page",
        ]:
            with self.subTest(domain=domain):
                self.assertEqual(UrlParser.get_platform(domain), "得物")

    def test_recognizes_lofter_domains(self):
        for domain in [
            "https://lofter.com/post/123",
            "https://www.lofter.com/front/detail",
            "https://emm3716958.lofter.com/post/74daebd2_34ec49f1a",
            "https://random-author.lofter.com/post/abc_def",
        ]:
            with self.subTest(domain=domain):
                self.assertEqual(UrlParser.get_platform(domain), "网易LOFTER")

    def test_recognizes_bilibili_short_link_domains(self):
        for url in [
            "https://b23.tv/BV1GJ411x7h7",
            "https://bili2233.cn/Wg2RMUm",
            "https://bili2233.cn/ep1734683",
            "https://bili22.cn/Wg2RMUm",
            "https://bili23.cn/Wg2RMUm",
            "https://bili33.cn/Wg2RMUm",
        ]:
            with self.subTest(url=url):
                self.assertEqual(UrlParser.get_platform(url), "哔哩哔哩")


class WebFetcherTest(unittest.TestCase):
    @staticmethod
    def response(location=None, status_code=200):
        response = Mock(status_code=status_code)
        response.headers = {"location": location} if location else {}
        response.raise_for_status.return_value = None
        return response

    def test_returns_supported_url_without_redirect(self):
        with patch("utils.web_fetcher.requests.get", return_value=self.response()):
            result = WebFetcher.fetch_redirect_url("https://www.douyin.com/video/123?noise=x")
        self.assertEqual(result, "https://www.douyin.com/video/123")

    def test_passes_zhihu_url_through_without_fetching_page(self):
        url = "https://www.zhihu.com/pin/2066168388699807826?native=1"
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url(url)
        get.assert_not_called()
        self.assertEqual(result, "https://www.zhihu.com/pin/2066168388699807826")

    def test_passes_lvzhou_url_through_without_fetching_page(self):
        url = "https://oasis.weibo.cn/v1/h5/share?sid=123456789"
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url(url)
        get.assert_not_called()
        self.assertEqual(result, url)

    def test_passes_weibo_url_through_without_fetching_page(self):
        url = "https://weibo.com/7352202247/5335900910264179"
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url(url)
        get.assert_not_called()
        self.assertEqual(result, url)

    def test_follows_relative_redirect(self):
        responses = [
            self.response("https://www.douyin.com/share/123"),
        ]
        with patch("utils.web_fetcher.requests.get", side_effect=responses):
            result = WebFetcher.fetch_redirect_url("https://v.douyin.com/a")
        self.assertEqual(result, "https://www.douyin.com/share/123")

    def test_rejects_unsupported_target_before_request(self):
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url("http://127.0.0.1:8051/admin")
        get.assert_not_called()
        self.assertIsNone(result)

    def test_rejects_redirect_before_requesting_unsupported_target(self):
        with patch(
            "utils.web_fetcher.requests.get",
            return_value=self.response("http://169.254.169.254/latest/meta-data/"),
        ) as get:
            result = WebFetcher.fetch_redirect_url("https://v.douyin.com/short-code")
        self.assertEqual(get.call_count, 1)
        self.assertIsNone(result)

    def test_rejects_credentials_and_nonstandard_ports(self):
        targets = (
            "https://user:password@www.douyin.com/video/1",
            "https://www.douyin.com:8080/video/1",
        )
        for target in targets:
            with self.subTest(target=target), patch("utils.web_fetcher.requests.get") as get:
                self.assertIsNone(WebFetcher.fetch_redirect_url(target))
                get.assert_not_called()

    def test_accepts_kuaishou_random_mobile_subdomain_redirect(self):
        redirect_url = "https://random-value.m.chenzhongtech.com/fw/photo/123?noise=x"
        with patch(
            "utils.web_fetcher.requests.get",
            return_value=self.response(redirect_url),
        ):
            result = WebFetcher.fetch_redirect_url("https://v.kuaishou.com/short-code")
        self.assertEqual(result, "https://random-value.m.chenzhongtech.com/fw/photo/123")

    def test_follows_qqmusic_short_link_and_preserves_mv_id(self):
        redirect_url = (
            "https://i2.y.qq.com/n3/other/pages/details/mv.html"
            "?ADTAG=share&vid=012XViNT0znYUR"
        )
        with patch(
            "utils.web_fetcher.requests.get",
            return_value=self.response(redirect_url),
        ):
            result = WebFetcher.fetch_redirect_url(
                "https://c6.y.qq.com/base/fcgi-bin/u?__=eZmYFaYs9yHY"
            )
        self.assertEqual(
            result,
            "https://i2.y.qq.com/n3/other/pages/details/mv.html?vid=012XViNT0znYUR",
        )

    def test_follows_netease_short_link_and_preserves_event_id(self):
        redirect_url = "https://y.music.163.com/m/event?id=37826361829&uid=5153433584&dlt=0846"
        with patch(
            "utils.web_fetcher.requests.get",
            return_value=self.response(redirect_url),
        ):
            result = WebFetcher.fetch_redirect_url("https://163cn.tv/beBkdACV")
        self.assertEqual(
            result,
            "https://y.music.163.com/m/event?id=37826361829&uid=5153433584",
        )

    def test_follows_kugou_short_link_and_preserves_mv_hash(self):
        redirect_url = (
            "https://m.kugou.com/mv/?hash=48da1fe5cbe4f8774f73160042377b1e"
            "&kgsscty1=link&sruserid=2369252937"
        )
        with patch("utils.web_fetcher.requests.get", return_value=self.response(redirect_url)):
            result = WebFetcher.fetch_redirect_url("https://t1.kugou.com/c/gw3TdYszNaiN")
        self.assertEqual(
            result,
            "https://m.kugou.com/mv?hash=48da1fe5cbe4f8774f73160042377b1e"
            "&sruserid=2369252937&kgsscty1=link",
        )

    def test_follows_dewu_short_link(self):
        redirect_url = (
            "https://m.dewu.com/rn-activity/community-share"
            "?trendId=514124663&shareId=8xEKQBm&noise=x"
        )
        with patch("utils.web_fetcher.requests.get", return_value=self.response(redirect_url)):
            result = WebFetcher.fetch_redirect_url("https://dw4.co/t/A/HmV2eJqiU")
        self.assertEqual(
            result,
            "https://m.dewu.com/rn-activity/community-share?trendId=514124663&shareId=8xEKQBm",
        )

    def test_follows_bilibili_short_link_domains(self):
        target = "https://www.bilibili.com/video/BV1QS4y1x7re?share_source=copy_web"
        for short_url in (
            "https://b23.tv/Wg2RMUm",
            "https://bili2233.cn/Wg2RMUm",
            "https://bili22.cn/Wg2RMUm",
            "https://bili23.cn/Wg2RMUm",
            "https://bili33.cn/Wg2RMUm",
        ):
            with self.subTest(short_url=short_url):
                with patch("utils.web_fetcher.requests.get", return_value=self.response(target)) as get:
                    result = WebFetcher.fetch_redirect_url(short_url)
                get.assert_called_once()
                self.assertEqual(result, "https://www.bilibili.com/video/BV1QS4y1x7re")

    def test_follows_multi_hop_bilibili_short_link(self):
        responses = [
            self.response("https://bili2233.cn/Wg2RMUm", status_code=301),
            self.response("https://www.bilibili.com/video/BV1QS4y1x7re", status_code=302),
        ]
        with patch("utils.web_fetcher.requests.get", side_effect=responses) as get:
            result = WebFetcher.fetch_redirect_url("http://bili2233.cn/Wg2RMUm")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(result, "https://www.bilibili.com/video/BV1QS4y1x7re")

    def test_passes_standard_bilibili_url_through_without_fetching_page(self):
        url = "https://www.bilibili.com/video/BV1QS4y1x7re?spm_id_from=333.1007"
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url(url)
        get.assert_not_called()
        self.assertEqual(result, "https://www.bilibili.com/video/BV1QS4y1x7re")

    def test_stops_before_login_or_verification_page(self):
        for blocked_path in ("/login", "/404", "/captcha", "/verify", "/error"):
            with self.subTest(blocked_path=blocked_path):
                with patch(
                    "utils.web_fetcher.requests.get",
                    return_value=self.response(f"https://www.douyin.com{blocked_path}"),
                ):
                    result = WebFetcher.fetch_redirect_url("https://www.douyin.com/video/123")
                self.assertEqual(result, "https://www.douyin.com/video/123")

    def test_returns_none_for_unsupported_final_domain(self):
        with patch("utils.web_fetcher.requests.get", return_value=self.response()) as get:
            self.assertIsNone(WebFetcher.fetch_redirect_url("https://unsupported.example/a"))
        get.assert_not_called()

    def test_rejects_unsupported_redirect_immediately(self):
        with patch(
            "utils.web_fetcher.requests.get",
            return_value=self.response("https://unsupported.example/next"),
        ) as get:
            self.assertIsNone(WebFetcher.fetch_redirect_url("https://v.douyin.com/start", max_redirects=5))
        self.assertEqual(get.call_count, 1)

    def test_recognizes_newly_supported_subdomains(self):
        self.assertEqual(UrlParser.get_platform("https://s.izuiyou.com/s/23Qeo"), "最右")
        self.assertEqual(UrlParser.get_platform("https://adshare.toutiao.com/s/123"), "今日头条")
        self.assertEqual(UrlParser.get_platform("https://mapp.api.weibo.cn/fx/abc.html"), "微博")
        self.assertEqual(UrlParser.get_platform("https://r.rednote.com/o/6h4JS617pN"), "小红书")
        self.assertEqual(UrlParser.get_platform("https://rednote.com/discovery/item/123"), "小红书")
        self.assertEqual(UrlParser.get_platform("https://www.rednote.com/explore/123"), "小红书")
        self.assertEqual(UrlParser.get_platform("https://so.douyin.com/video/detail?aweme_id=7652291748056286547"), "抖音")
        self.assertEqual(UrlParser.get_platform("https://mbdlite.baidu.com/newspage/data/videolanding?nid=sv_123"), "好看视频")
        self.assertEqual(UrlParser.get_platform("https://klingai.com/h5-app/share?work_id=330343107251090"), "可灵AI")
        self.assertEqual(UrlParser.get_platform("https://www.klingai.com/h5-app/share?work_id=330343107251090"), "可灵AI")
        self.assertEqual(UrlParser.get_platform("https://aka.doubaocdn.com/s/1YhxpyXRVS"), "豆包")

    def test_preserves_and_extracts_so_douyin_aweme_id(self):
        url = "https://so.douyin.com/video/detail?aweme_id=7652291748056286547&awemeType=0&enter_from=general_search"
        cleaned = UrlParser.extract_video_address(url)
        self.assertEqual(cleaned, "https://so.douyin.com/video/detail?aweme_id=7652291748056286547")
        self.assertEqual(UrlParser.get_video_id(cleaned), "7652291748056286547")

    def test_follows_baidu_mr_through_mbdlite_redirect(self):
        hop1 = self.response("https://mbdlite.baidu.com/r/abc")
        hop2 = self.response("https://mbd.baidu.com/newspage/data/videolanding?nid=sv_4656065267752448310&noise=1")
        with patch("utils.web_fetcher.requests.get", side_effect=[hop1, hop2]) as get:
            result = WebFetcher.fetch_redirect_url("https://mr.baidu.com/r/28lkK8rdUCA")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(result, "https://mbd.baidu.com/newspage/data/videolanding?nid=sv_4656065267752448310")

    def test_passes_aka_doubaocdn_short_link_through_to_parser(self):
        with patch("utils.web_fetcher.requests.get") as get:
            result = WebFetcher.fetch_redirect_url("https://aka.doubaocdn.com/s/1YhxpyXRVS")
        get.assert_not_called()
        self.assertEqual(result, "https://aka.doubaocdn.com/s/1YhxpyXRVS")

    def test_resolves_rednote_short_link_redirect(self):
        target = (
            "https://www.xiaohongshu.com/discovery/item/6a3eb802000000000803e4c7"
            "?xsec_token=tok123&xsec_source=app_share&noise=1"
        )
        with patch("utils.web_fetcher.requests.get", return_value=self.response(target)) as get:
            result = WebFetcher.fetch_redirect_url("https://r.rednote.com/o/6h4JS617pN")
        self.assertEqual(get.call_count, 1)
        self.assertEqual(
            result,
            "https://www.xiaohongshu.com/discovery/item/6a3eb802000000000803e4c7?xsec_token=tok123&xsec_source=app_share",
        )

    def test_preserves_wechat_mp_url_parameters(self):
        v_url = "https://mp.weixin.qq.com/s?t=pages/video_detail_new&item_show_type=16&vid=wxv_123&__biz=MzAwMjMwMDAzMQ==&sn=abc"
        res_v = UrlParser.extract_video_address(v_url)
        self.assertIn("t=pages/video_detail_new", res_v)
        self.assertIn("vid=wxv_123", res_v)
        self.assertIn("item_show_type=16", res_v)
        self.assertIn("__biz=MzAwMjMwMDAzMQ==", res_v)

        art_url = "https://mp.weixin.qq.com/s?__biz=MzAwMjMwMDAzMQ==&mid=123&idx=1&sn=abc&chksm=xyz"
        res_a = UrlParser.extract_video_address(art_url)
        self.assertIn("chksm=xyz", res_a)
        self.assertIn("__biz=MzAwMjMwMDAzMQ==", res_a)

    def test_returns_none_on_request_error_or_invalid_input(self):
        with patch(
            "utils.web_fetcher.requests.get",
            side_effect=requests.RequestException("network error"),
        ):
            self.assertIsNone(WebFetcher.fetch_redirect_url("https://www.douyin.com/video/1"))
        self.assertIsNone(WebFetcher.fetch_redirect_url(None))
        self.assertIsNone(WebFetcher.fetch_redirect_url("", max_redirects=0))

    def test_preserves_merged_xianyu_and_kugou_parameters(self):
        xianyu_url = "https://www.goofish.com/item?id=1&shareurl=abc&short_name=xyz&sp_tk=tok&noise=1"
        res_xy = UrlParser.extract_video_address(xianyu_url)
        self.assertIn("id=1", res_xy)
        self.assertIn("shareurl=abc", res_xy)
        self.assertIn("short_name=xyz", res_xy)
        self.assertIn("sp_tk=tok", res_xy)
        self.assertNotIn("noise=1", res_xy)

        kugou_url = "https://t1.kugou.com/song.html?hash=abc&chl=weixin&noise=1"
        res_kg = UrlParser.extract_video_address(kugou_url)
        self.assertIn("hash=abc", res_kg)
        self.assertIn("chl=weixin", res_kg)
        self.assertNotIn("noise=1", res_kg)

    def test_html_video_extractor_meta_content_before_property(self):
        from utils.html_video_extractor import HtmlVideoExtractor

        html = (
            '<html><head>'
            '<meta content="测试标题" property="og:title">'
            '<meta content="https://cdn.example.com/cover.jpg" property="og:image">'
            '<meta content="https://cdn.example.com/video.mp4" property="og:url">'
            '</head></html>'
        )
        extracted = HtmlVideoExtractor._extract_from_meta(html)
        self.assertEqual(extracted["title"], "测试标题")
        self.assertEqual(extracted["cover_url"], "https://cdn.example.com/cover.jpg")
        self.assertEqual(extracted["video_url"], "https://cdn.example.com/video.mp4")


if __name__ == "__main__":
    unittest.main()
