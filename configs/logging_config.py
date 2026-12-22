import logging
import os
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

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


_VALID_LOG_LEVELS = {
    'DEBUG': logging.DEBUG,
    'INFO': logging.INFO,
    'WARNING': logging.WARNING,
    'WARN': logging.WARNING,
    'ERROR': logging.ERROR,
    'CRITICAL': logging.CRITICAL,
}


def _resolve_log_level(raw_level) -> int:
    name = (raw_level or '').strip().upper()
    if not name:
        return logging.INFO
    if name in _VALID_LOG_LEVELS:
        return _VALID_LOG_LEVELS[name]
    sys.stderr.write(f"[Warning] 无效的 LOG_LEVEL={raw_level!r}，已回退为 INFO\n")
    return logging.INFO


def _resolve_log_to_file(raw_value) -> bool:
    value = (raw_value or '').strip().lower()
    if not value or value in {'1', 'true', 'yes', 'on'}:
        return True
    if value in {'0', 'false', 'no', 'off'}:
        return False
    sys.stderr.write(f"[Warning] 无效的 LOG_TO_FILE={raw_value!r}，已回退为 true\n")
    return True


# 使用 pathlib 创建目录
log_path = Path('logs/media_parser.log')

# 配置日志格式与环境变量控制
LOG_FORMAT = '%(asctime)s - %(levelname)s - %(name)s:%(lineno)d - %(message)s'
LOG_LEVEL = _resolve_log_level(os.getenv('LOG_LEVEL'))
LOG_TO_FILE = _resolve_log_to_file(os.getenv('LOG_TO_FILE'))

handlers = [logging.StreamHandler(sys.stdout)]

if LOG_TO_FILE:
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
    level=LOG_LEVEL,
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
