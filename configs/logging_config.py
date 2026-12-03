import logging
import os
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler

try:
    import fcntl
except ImportError:  # Windows 等非 POSIX 环境优雅降级
    fcntl = None


class _MultiProcessRotatingFileHandler(RotatingFileHandler):
    """基于文件锁与 inode 检测的轻量多进程安全日志轮转处理器。"""

    def __init__(self, filename, *args, **kwargs):
        super().__init__(filename, *args, **kwargs)
        self._lock_path = f"{self.baseFilename}.lock"

    def _reopen_if_rotated(self):
        if self.stream is None:
            return
        try:
            current_ino = os.stat(self.baseFilename).st_ino
            stream_ino = os.fstat(self.stream.fileno()).st_ino
            if current_ino != stream_ino:
                self.stream.close()
                self.stream = self._open()
        except OSError:
            try:
                self.stream.close()
            except Exception:
                pass
            self.stream = self._open()

    def emit(self, record):
        if fcntl is None:
            return super().emit(record)
        try:
            with open(self._lock_path, "a", encoding="utf-8") as lock_file:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
                try:
                    self._reopen_if_rotated()
                    super().emit(record)
                finally:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
        except OSError:
            super().emit(record)


# 使用 pathlib 创建目录
log_path = Path('logs/media_parser.log')

# 配置日志格式
LOG_FORMAT = '%(asctime)s - %(levelname)s - %(name)s:%(lineno)d - %(message)s'

handlers = [logging.StreamHandler(sys.stdout)]

try:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = _MultiProcessRotatingFileHandler(
        str(log_path),
        maxBytes=10 * 1024 * 1024,  # 每个日志文件最大 10MB
        backupCount=5,              # 保留 5 个备份文件
        encoding='utf-8'
    )
    handlers.append(file_handler)
except (PermissionError, OSError) as e:
    sys.stderr.write(f"[Warning] 日志文件无写入权限，已降级为仅控制台日志输出: {e}\n")

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=handlers
)

def get_logger(name: str) -> logging.Logger:
    """
    获取项目命名空间下的模块 logger。
    推荐用法：在每个模块开头使用
    from configs.logging_config import get_logger
    logger = get_logger(__name__)
    """
    return logging.getLogger(f'media_parser.{name}')
