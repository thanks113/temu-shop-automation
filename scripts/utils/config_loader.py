#!/home/hermes/.local/bin/uv run
"""
Temu 自动化工具 — 配置文件加载模块
纯Python实现，无需yaml库依赖，支持config.yaml的标准YAML子集。
"""

import os
import re
import json

_CONFIG_CACHE = None


def _parse_yaml(text):
    """简易YAML解析器，支持嵌套字典和注释。"""
    lines = text.split('\n')
    result = {}
    stack = [(result, 0)]  # (current_dict, indent_level)

    for line in lines:
        # 去掉前后空白
        stripped = line.strip()

        # 跳过空行和纯注释行
        if not stripped or stripped.startswith('#'):
            continue

        # 计算缩进
        indent = len(line) - len(line.lstrip())

        # 去掉行内注释 (在值之后的#)
        # 但要注意避免去掉引号内的#
        in_quote = False
        quote_char = None
        clean_line = ''
        for i, ch in enumerate(stripped):
            if ch in ('"', "'") and (i == 0 or stripped[i-1] != '\\'):
                if in_quote and ch == quote_char:
                    in_quote = False
                elif not in_quote:
                    in_quote = True
                    quote_char = ch
            if ch == '#' and not in_quote:
                break
            clean_line += ch
        clean_line = clean_line.strip()

        if not clean_line:
            continue

        # 解析键值对
        if ':' in clean_line:
            colon_idx = clean_line.index(':')
            key = clean_line[:colon_idx].strip()
            # 去掉可能的引号
            key = key.strip('"').strip("'")
            value_part = clean_line[colon_idx + 1:].strip()

            # 找到当前缩进层级对应的父字典
            while stack and stack[-1][1] >= indent:
                stack.pop()
            if not stack:
                stack.append((result, 0))

            current_dict = stack[-1][0]

            # 判断值类型
            if value_part == '':
                # 这是一个嵌套字典的开始
                new_dict = {}
                current_dict[key] = new_dict
                stack.append((new_dict, indent))
            else:
                # 普通键值对
                current_dict[key] = _parse_yaml_value(value_part)

    return result


def _parse_yaml_value(value):
    """解析YAML标量值。"""
    value = value.strip()

    # 去掉引号
    if (value.startswith('"') and value.endswith('"')) or \
       (value.startswith("'") and value.endswith("'")):
        return value[1:-1]

    # 布尔值
    if value.lower() in ('true', 'yes', 'on'):
        return True
    if value.lower() in ('false', 'no', 'off'):
        return False

    # 数字
    try:
        if '.' in value:
            return float(value)
        return int(value)
    except ValueError:
        pass

    # 字符串
    return value


def load_config(config_path=None):
    """
    加载配置文件。
    
    Args:
        config_path: 配置文件路径，默认查找 config.yaml
    
    Returns:
        dict: 配置字典
    """
    global _CONFIG_CACHE

    if _CONFIG_CACHE is not None:
        return _CONFIG_CACHE

    if config_path is None:
        # 自动查找 config.yaml
        search_paths = [
            os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'config.yaml'),
            os.path.join(os.getcwd(), 'config.yaml'),
            os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.yaml'),
        ]
        for p in search_paths:
            if os.path.exists(p):
                config_path = p
                break

    if config_path and os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            content = f.read()
        config = _parse_yaml(content)
        _CONFIG_CACHE = config
        return config

    print(f"⚠️ 配置文件未找到: {config_path}")
    print(f"   请复制 config.example.yaml 为 config.yaml 并修改配置")
    return {}


if __name__ == '__main__':
    # 测试配置加载
    cfg = load_config()
    print(json.dumps(cfg, ensure_ascii=False, indent=2))
