# HoshinoBot/hoshino/modules/group_daily_analysis/core/config.py
import json
import os
import hoshino
from typing import Any, Dict, List, Optional

class ConfigManager:
    def __init__(self, plugin_root: str):
        self.plugin_root = plugin_root
        self.config_path = os.path.join(self.plugin_root, 'config.json')
        self.config = {}
        self.reload_config()
        self._pyppeteer_available = False
        self._pyppeteer_version = None
        self._check_pyppeteer_availability()

    def reload_config(self):
        """从config.json加载配置"""
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = json.load(f)
            hoshino.logger.info("群分析插件配置加载成功。")
        except FileNotFoundError:
            hoshino.logger.error("群分析插件配置文件 config.json 不存在！将为您创建一个默认配置。")
            self._create_default_config()
            self.reload_config()
        except json.JSONDecodeError:
            hoshino.logger.error("群分析插件配置文件 config.json 格式错误！")

    def _create_default_config(self):
        """创建一个默认的配置文件"""
        default_config = {
            "global_settings": {
                "max_messages": 1000, 
                "analysis_days": 1, 
                "daily_cutoff_hour": 5,
                "min_messages_threshold": 50, 
                "topic_analysis_enabled": True,
                "user_title_analysis_enabled": True, 
                "max_topics": 5, 
                "max_user_titles": 8,
                "max_golden_quotes": 5, 
                "max_query_rounds": 35, 
                "llm_timeout": 120,
                "llm_retries": 2, 
                "llm_backoff": 3, 
                "custom_api_key": "",
                "custom_api_base_url": "", 
                "custom_model_name": "",
                "bot_qq_id": "", 
                "filter_bots": True,
                "image_output_dir": "img_reports",
                "pdf_output_dir": "pdf_reports",
            },
            "group_settings": {}
        }
        self.config = default_config
        self.save_config()

    def save_config(self):
        """保存配置到config.json"""
        try:
            with open(self.config_path, 'w', encoding='utf-8') as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
            return True
        except Exception as e:
            hoshino.logger.error(f"保存配置文件失败: {e}")
            return False

    def _get_global_value(self, key: str, default: Any) -> Any:
        return self.config.get("global_settings", {}).get(key, default)

    def _get_group_value(self, group_id: str, key: str, default: Any) -> Any:
        return self.config.get("group_settings", {}).get(group_id, {}).get(key, default)

    def get_group_setting(self, group_id: str, key: str, default: Any = None) -> Any:
        """获取指定群的配置，如果不存在则返回全局默认值"""
        group_value = self._get_group_value(group_id, key, None)
        if group_value is not None:
            return group_value
        # 'enabled' 和 'auto_analysis_time' 是群组特有的，没有全局默认值
        if key in ["enabled", "auto_analysis_time"]:
            return default
        return self._get_global_value(key, default)

    def set_group_setting(self, group_id: str, key: str, value: Any):
        """动态修改群配置并保存"""
        if "group_settings" not in self.config:
            self.config["group_settings"] = {}
        if group_id not in self.config["group_settings"]:
            self.config["group_settings"][group_id] = {}
        self.config["group_settings"][group_id][key] = value
        return self.save_config()

    def get_enabled_groups(self) -> List[str]:
        """获取所有启用了自动分析的群组列表"""
        enabled_groups = []
        for group_id, settings in self.config.get("group_settings", {}).items():
            if settings.get("enable_auto_analysis", False):
                enabled_groups.append(group_id)
        return enabled_groups

    def is_group_enabled(self, group_id: str) -> bool:
        """检查群组是否启用功能"""
        return self._get_group_value(group_id, "enabled", False)

    def add_enabled_group(self, group_id: str):
        self.set_group_setting(group_id, "enabled", True)

    def remove_enabled_group(self, group_id: str):
        self.set_group_setting(group_id, "enabled", False)
        
    def get_group_output_format(self, group_id: str) -> str:
        return self.get_group_setting(group_id, "output_format", "image")

    def get_group_auto_analysis_time(self, group_id: str) -> str:
        return self.get_group_setting(group_id, "auto_analysis_time", "09:00")

    def is_auto_analysis_enabled_for_group(self, group_id: str) -> bool:
        return self._get_group_value(group_id, "enable_auto_analysis", False)

    # --- 全局配置的 get 方法 ---
    def get_max_messages(self) -> int: return self._get_global_value("max_messages", 1000)
    def get_analysis_days(self) -> int: return self._get_global_value("analysis_days", 1)
    def get_daily_cutoff_hour(self) -> int: return self._get_global_value("daily_cutoff_hour", 5)
    def get_min_messages_threshold(self) -> int: return self._get_global_value("min_messages_threshold", 50)
    def get_topic_analysis_enabled(self) -> bool: return self._get_global_value("topic_analysis_enabled", True)
    def get_user_title_analysis_enabled(self) -> bool: return self._get_global_value("user_title_analysis_enabled", True)
    def get_max_topics(self) -> int: return self._get_global_value("max_topics", 5)
    def get_max_user_titles(self) -> int: return self._get_global_value("max_user_titles", 8)
    def get_max_golden_quotes(self) -> int: return self._get_global_value("max_golden_quotes", 5)
    def get_max_query_rounds(self) -> int: return self._get_global_value("max_query_rounds", 35)
    def get_llm_timeout(self) -> int: return self._get_global_value("llm_timeout", 120)
    def get_llm_retries(self) -> int: return self._get_global_value("llm_retries", 2)
    def get_llm_backoff(self) -> int: return self._get_global_value("llm_backoff", 3)
    def get_custom_api_key(self) -> str: return self._get_global_value("custom_api_key", "")
    def get_custom_api_base_url(self) -> str: return self._get_global_value("custom_api_base_url", "")
    def get_custom_model_name(self) -> str: return self._get_global_value("custom_model_name", "")
    def get_bot_qq_id(self) -> str: return str(self._get_global_value("bot_qq_id", ""))
    def get_filter_bots(self) -> bool: return self._get_global_value("filter_bots", True)
    def get_image_output_dir(self) -> str: return self._get_global_value("image_output_dir", "img_reports")
    def get_pdf_output_dir(self) -> str: return self._get_global_value("pdf_output_dir", "pdf_reports")
    # def get_pdf_filename_format(self) -> str: return self._get_global_value("pdf_filename_format", "群聊分析报告_{group_id}_{date}.pdf")

    @property
    def pyppeteer_available(self) -> bool: return self._pyppeteer_available
    @property
    def pyppeteer_version(self) -> str: return self._pyppeteer_version

    def _check_pyppeteer_availability(self):
        try:
            import pyppeteer
            self._pyppeteer_available = True
            self._pyppeteer_version = getattr(pyppeteer, '__version__', 'unknown')
            hoshino.logger.info(f"pyppeteer {self._pyppeteer_version} 已安装，PDF/Image 功能可用。")
        except ImportError:
            self._pyppeteer_available = False
            hoshino.logger.warning("pyppeteer 未安装，PDF/Image 功能不可用。请使用 /安装PDF 命令安装。")

    def reload_pyppeteer(self):
        hoshino.logger.info("正在重新检查 pyppeteer 可用性...")
        self._check_pyppeteer_availability()
        return self.pyppeteer_available