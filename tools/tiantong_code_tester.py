#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""天瞳代码测试工具

简单测试天瞳规范代码的输入输出格式是否正确。
"""

import ast
import re
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Union

from pydantic import BaseModel

from metagpt.logs import logger
from metagpt.tools.tool_registry import register_tool

FORBIDDEN_KEYWORDS = {
    "os": "检测到包含 'os' 的字符，违反天瞳安全规范",
    "print": "检测到 print 语句，违反天瞳安全规范",
    "loguru": "检测到 loguru 相关引用，违反天瞳安全规范",
    "load": "检测到包含 load 的命名，违反天瞳安全规范",
    "read": "检测到包含 read 的命名，违反天瞳安全规范",
    "dump": "检测到包含 dump 的命名，违反天瞳安全规范",
    "create": "检测到包含 create 的命名，违反天瞳安全规范",
    "where": "检测到包含 where 的命名，违反天瞳安全规范",
}

OS_STRICT_PATTERN = re.compile(r"(^|[^0-9a-zA-Z])os([^0-9a-zA-Z]|$)")


def _is_stdlib_module(module_name: str) -> bool:
    """检查模块是否为 Python 标准库模块
    
    使用 sys.stdlib_module_names (Python 3.10+) 或保守的后备列表。
    """
    # Python 3.10+ 提供了 stdlib_module_names
    if hasattr(sys, "stdlib_module_names"):
        return module_name in sys.stdlib_module_names
    
    # 保守的后备列表：常见的标准库模块
    # 这个列表不完整，但涵盖了最常用的标准库
    common_stdlib = {
        "abc", "aifc", "argparse", "array", "ast", "asynchat", "asyncio", "asyncore",
        "atexit", "audioop", "base64", "bdb", "binascii", "binhex", "bisect", "builtins",
        "bz2", "calendar", "cgi", "cgitb", "chunk", "cmath", "cmd", "code", "codecs",
        "codeop", "collections", "colorsys", "compileall", "concurrent", "configparser",
        "contextlib", "contextvars", "copy", "copyreg", "crypt", "csv", "ctypes",
        "curses", "dataclasses", "datetime", "dbm", "decimal", "difflib", "dis",
        "distutils", "doctest", "email", "encodings", "enum", "errno", "faulthandler",
        "fcntl", "filecmp", "fileinput", "fnmatch", "formatter", "fractions", "ftplib",
        "functools", "gc", "getopt", "getpass", "gettext", "glob", "graphlib", "grp",
        "gzip", "hashlib", "heapq", "hmac", "html", "http", "imaplib", "imghdr", "imp",
        "importlib", "inspect", "io", "ipaddress", "itertools", "json", "keyword",
        "lib2to3", "linecache", "locale", "logging", "lzma", "mailbox", "mailcap",
        "marshal", "math", "mimetypes", "mmap", "modulefinder", "multiprocessing",
        "netrc", "nis", "nntplib", "numbers", "operator", "optparse", "ossaudiodev",
        "parser", "pathlib", "pdb", "pickle", "pickletools", "pipes", "pkgutil",
        "platform", "plistlib", "poplib", "posix", "posixpath", "pprint", "profile",
        "pstats", "pty", "pwd", "py_compile", "pyclbr", "pydoc", "queue", "quopri",
        "random", "re", "readline", "reprlib", "resource", "rlcompleter", "runpy",
        "sched", "secrets", "select", "selectors", "shelve", "shlex", "shutil", "signal",
        "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver", "spwd", "sqlite3",
        "ssl", "stat", "statistics", "string", "stringprep", "struct", "subprocess",
        "sunau", "symbol", "symtable", "sysconfig", "syslog", "tabnanny", "tarfile",
        "telnetlib", "tempfile", "termios", "test", "textwrap", "threading", "time",
        "timeit", "tkinter", "token", "tokenize", "tomllib", "trace", "traceback",
        "tracemalloc", "tty", "turtle", "turtledemo", "types", "typing", "unicodedata",
        "unittest", "urllib", "uu", "uuid", "venv", "warnings", "wave", "weakref",
        "webbrowser", "winreg", "winsound", "wsgiref", "xdrlib", "xml", "xmlrpc",
        "zipapp", "zipfile", "zipimport", "zlib", "_thread",
    }
    return module_name in common_stdlib


class TiantongCodeTester(BaseModel):
    """天瞳代码测试核心类

    简单测试天瞳规范代码的输入输出格式是否正确。
    """

    def __init__(self, **data):
        super().__init__(**data)

    def _read_file_content(self, file_path: Union[str, Path]) -> str:
        """读取文件内容"""
        try:
            return Path(file_path).read_text(encoding="utf-8")
        except Exception as e:
            logger.error(f"读取文件失败 {file_path}: {e}")
            return ""

    def _check_forbidden_keywords(self, code_text: str, code_file: Union[str, Path]) -> Optional[str]:
        """检查代码中是否包含违禁关键字，并提供精确定位"""
        lines = code_text.splitlines()
        lower_lines = [line.lower() for line in lines]

        for line_no, line in enumerate(lower_lines, start=1):
            snippet = lines[line_no - 1].strip()
            for keyword, message in FORBIDDEN_KEYWORDS.items():
                if keyword == "os":
                    if OS_STRICT_PATTERN.search(line):
                        return f"{message}（违禁词: {keyword}, 文件: {code_file}, 行: {line_no}, 片段: {snippet}）"
                else:
                    if keyword in line:
                        return f"{message}（违禁词: {keyword}, 文件: {code_file}, 行: {line_no}, 片段: {snippet}）"
        return None

    def test_tiantong_code(self, code_file: Union[str, Path]) -> Dict[str, Any]:
        """测试天瞳代码的输入输出格式"""
        try:
            code = self._read_file_content(code_file)
            if not code:
                return {"success": False, "error": f"无法读取文件: {code_file}"}

            keyword_error = self._check_forbidden_keywords(code, code_file)
            if keyword_error:
                return {"success": False, "error": keyword_error}

            # AST进行代码分析
            try:
                tree = ast.parse(code)
            except SyntaxError as e:
                line_no = getattr(e, "lineno", "unknown")
                text = getattr(e, "text", "").strip() if getattr(e, "text", None) else ""
                return {
                    "success": False,
                    "error": f"代码语法错误: {e.msg}（文件: {code_file}, 行: {line_no}, 片段: {text}）",
                }

            # 检查包使用限制
            # 允许的第三方包白名单
            allowed_third_party_packages = {
                "Event",
                "pandas",
                "numpy",
                "scipy",
                "matplotlib",
                "pywt",
                "openpyxl",
                "tensorflow",
                "xlrd",
                "torch",
                "keras",
                "sklearn",
            }
            
            # 明确禁止的标准库模块
            banned_stdlib_modules = {"os", "sys"}

            # 使用AST分析导入语句
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        module_name = alias.name.split(".")[0]
                        
                        # 检查是否为明确禁止的模块
                        if module_name in banned_stdlib_modules:
                            return {
                                "success": False,
                                "error": (
                                    f"使用了禁止的模块: {module_name}。"
                                    f"天瞳规范禁止使用 os 和 sys 模块（文件: {code_file}, 行: {node.lineno}）"
                                ),
                            }
                        
                        # 检查是否在第三方白名单中
                        if module_name in allowed_third_party_packages:
                            continue
                        
                        # 检查是否为标准库模块
                        if _is_stdlib_module(module_name):
                            continue
                        
                        # 不在白名单且不是标准库，拒绝
                        return {
                            "success": False,
                            "error": (
                                f"使用了不允许的第三方包: {module_name}。"
                                f"第三方包必须在天瞳规范白名单中，或使用 Python 标准库（os/sys 除外）"
                                f"（文件: {code_file}, 行: {node.lineno}）"
                            ),
                        }
                        
                elif isinstance(node, ast.ImportFrom):
                    # Skip relative imports (e.g., from .module import foo)
                    # These reference local package code, not external dependencies
                    if node.level > 0:
                        continue
                    
                    if node.module:
                        module_name = node.module.split(".")[0]
                        
                        # 检查是否为明确禁止的模块
                        if module_name in banned_stdlib_modules:
                            return {
                                "success": False,
                                "error": (
                                    f"使用了禁止的模块: {module_name}。"
                                    f"天瞳规范禁止使用 os 和 sys 模块（文件: {code_file}, 行: {node.lineno}）"
                                ),
                            }
                        
                        # 检查是否在第三方白名单中
                        if module_name in allowed_third_party_packages:
                            continue
                        
                        # 检查是否为标准库模块
                        if _is_stdlib_module(module_name):
                            continue
                        
                        # 不在白名单且不是标准库，拒绝
                        return {
                            "success": False,
                            "error": (
                                f"使用了不允许的第三方包: {module_name}。"
                                f"第三方包必须在天瞳规范白名单中，或使用 Python 标准库（os/sys 除外）"
                                f"（文件: {code_file}, 行: {node.lineno}）"
                            ),
                        }

            main_compute_found = False
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef) and node.name == "main_compute":
                    main_compute_found = True
                    line_no = getattr(node, "lineno", "unknown")
                    # 检查函数参数数量
                    if len(node.args.args) != 1:
                        return {
                            "success": False,
                            "error": ("main_compute函数应该有且仅有一个参数" f"（文件: {code_file}, 行: {line_no}）"),
                        }
                    break

            if not main_compute_found:
                return {"success": False, "error": f"未找到main_compute函数定义（文件: {code_file}）"}

            return {"success": True, "message": "代码格式和功能测试通过"}

        except Exception as e:
            return {"success": False, "error": f"检测失败（文件: {code_file}）: {e}"}


@register_tool(tags=["code_testing", "csair", "validation"], include_functions=["test_tiantong_code"])
class TiantongTester:
    """天瞳代码测试工具

    简单测试天瞳规范代码的输入输出格式。
    """

    def __init__(self):
        self.tester = TiantongCodeTester()

    def test_tiantong_code(self, code_file: str) -> str:
        """测试天瞳代码的输入输出格式"""
        try:
            test_result = self.tester.test_tiantong_code(code_file)

            if not test_result.get("success", False):
                return f"❌ 测试失败: {test_result.get('error', '未知错误')}"

            return f"✅ 测试通过: {test_result.get('message', '代码格式正确')}"

        except Exception as e:
            return f"❌ 测试异常: {e}"
