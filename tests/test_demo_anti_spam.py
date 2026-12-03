import os
import tempfile
import unittest
from app import create_app
from src.api.access import generate_frontend_token, rate_limiter


from unittest.mock import Mock, patch


class DemoAntiSpamTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": os.path.join(self.temp_dir.name, "test.db"),
        })
        self.client = self.app.test_client()
        with self.app.app_context():
            rate_limiter.reset()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_honeypot_trap_rejection(self):
        """测试盲填蜜罐字段 website 的自动化请求被拒绝 400"""
        response = self.client.post("/api/parse", json={
            "text": "https://v.douyin.com/abc1234/",
            "website": "bot-filled-trap"
        })
        self.assertEqual(response.status_code, 400)
        data = response.get_json()
        self.assertFalse(data["succ"])
        self.assertEqual(data["error_code"], "INVALID_REQUEST")

    @patch("src.api.parse.WebFetcher.fetch_redirect_url", return_value="https://www.douyin.com/video/7341234567890123456")
    @patch("src.api.parse.ParserFactory.create_parser")
    def test_ip_rate_limiting(self, mock_factory, mock_fetch):
        """测试同一 IP 短时间内超过 5 次体验请求被限流 429"""
        mock_parser = Mock()
        mock_parser.get_title_content.return_value = "测试"
        mock_parser.get_real_video_url.return_value = "https://example.com/a.mp4"
        mock_parser.get_video_list.return_value = []
        mock_parser.get_cover_photo_url.return_value = None
        mock_parser.get_author_info.return_value = None
        mock_parser.get_image_list.return_value = []
        mock_parser.get_audio_url.return_value = None
        mock_parser.get_subtitles.return_value = None
        mock_factory.return_value = mock_parser

        self.app.testing = False
        with self.app.app_context():
            token = generate_frontend_token()
        headers = {
            "Origin": "http://localhost",
            "X-Frontend-Token": token,
        }
        # 前 5 次成功处理（频率校验通过）
        for i in range(5):
            res = self.client.post("/api/parse", json={"text": f"https://v.douyin.com/test{i}/"}, headers=headers)
            self.assertNotEqual(res.status_code, 429)

        # 第 6 次被 IP 限流 429 拦截
        res6 = self.client.post("/api/parse", json={"text": "https://v.douyin.com/test6/"}, headers=headers)
        self.assertEqual(res6.status_code, 429)
        data6 = res6.get_json()
        self.assertFalse(data6["succ"])
        self.assertEqual(data6["error_code"], "RATE_LIMITED")
        self.assertIn("体验解析过于频繁", data6["retdesc"])

    def test_rejected_ip_does_not_exhaust_global_rate_limit(self):
        """单 IP 超限被拒后不应继续扣减全局或其他共享维度的配额。"""
        with self.app.app_context():
            # IP A 消耗完 2 次单 IP 额度（全局上限为 4）
            for _ in range(2):
                self.assertIsNone(rate_limiter.consume_many([("demo_ip:1.1.1.1", 2, 60), ("demo_global", 4, 60)]))
            # IP A 再连续刷 10 次均被单 IP 拦截，不应污染 demo_global
            for _ in range(10):
                exceeded = rate_limiter.consume_many([("demo_ip:1.1.1.1", 2, 60), ("demo_global", 4, 60)])
                self.assertEqual(exceeded, ("demo_ip:1.1.1.1", 2))
            # IP B 仍然可以正常使用剩余的 2 次全局额度
            for _ in range(2):
                self.assertIsNone(rate_limiter.consume_many([("demo_ip:2.2.2.2", 2, 60), ("demo_global", 4, 60)]))
            # 第 5 次才真正触发全局上限
            exceeded = rate_limiter.consume_many([("demo_ip:3.3.3.3", 2, 60), ("demo_global", 4, 60)])
            self.assertEqual(exceeded, ("demo_global", 4))


if __name__ == "__main__":
    unittest.main()
