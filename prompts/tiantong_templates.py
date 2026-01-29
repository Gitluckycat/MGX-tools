#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TianTong代码生成模板和提示词

统一管理所有TianTong转换器的模板、提示词和配置。
"""

from datetime import datetime
# ============================================================================
# 通用配置和工具函数
# ============================================================================


def get_current_date():
    """获取当前日期字符串"""
    return datetime.now().strftime("%Y-%m-%d")


def parse_time_to_timestamp(time_value):
    """将时间字符串或时间戳转换为浮点数时间戳
    
    参数:
        time_value: 可以是字符串（如 "2025-12-30 04:29:35"）或数值类型
        
    返回:
        float: Unix时间戳（秒）
    """
    if isinstance(time_value, str):
        try:
            # 尝试解析常见的时间格式
            dt = datetime.strptime(time_value, "%Y-%m-%d %H:%M:%S")
            return dt.timestamp()
        except ValueError:
            # 如果格式不匹配，尝试其他常见格式
            for fmt in ["%Y-%m-%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]:
                try:
                    dt = datetime.strptime(time_value, fmt)
                    return dt.timestamp()
                except ValueError:
                    continue
            # 如果所有格式都失败，尝试直接转换为浮点数
            return float(time_value)
    return float(time_value)


def convert_context_time_to_timestamp(context):
    """统一转换context中所有传感器的Time列为时间戳
    
    该函数应在main_compute开头调用，将所有Time列从字符串格式转换为浮点数时间戳。
    转换后，监控逻辑中的所有时间计算都可以直接使用数值运算，无需再处理字符串转换。
    
    参数:
        context: 原始context字典，Time列可能是字符串格式
        
    返回:
        dict: 转换后的context，所有Time列都是浮点数时间戳数组
    """
    if not isinstance(context, dict) or not context:
        return {}

    def _iter_time(x):
        """将Time字段归一为可迭代的一维序列（兼容numpy 0维标量）。"""
        if x is None:
            return ()
        if isinstance(x, (list, tuple)):
            return x
        if isinstance(x, (str, int, float)):
            return (x,)
        if getattr(x, "ndim", None) == 0 and callable(getattr(x, "item", None)):
            try:
                return (x.item(),)
            except Exception:
                return (x,)
        if isinstance(x, dict):  # 避免把mapping当作序列迭代key
            return (x,)
        try:
            return list(x)
        except Exception:
            return (x,)

    def _to_ts(v):
        if v is None:
            return 0.0
        try:
            return float(parse_time_to_timestamp(v))
        except Exception:
            try:
                return float(v)
            except Exception:
                return 0.0

    converted_context = {}
    for sensor_name, sensor_data in context.items():
        if not isinstance(sensor_data, dict):
            converted_context[sensor_name] = sensor_data
            continue
        converted_sensor = dict(sensor_data)
        if "Time" in sensor_data:
            converted_sensor["Time"] = [_to_ts(t) for t in _iter_time(sensor_data.get("Time"))]
        converted_context[sensor_name] = converted_sensor
    return converted_context


def _build_time_converter_snippet() -> str:
    """构建用于提示词注入的时间转换源码片段。"""
    # 这里直接使用硬编码的字符串，避免使用 inspect 和 textwrap
    # 注意：这里的代码必须与本文件上方的函数定义保持一致
    
    parse_time_code = r'''def parse_time_to_timestamp(time_value):
    """将时间字符串或时间戳转换为浮点数时间戳
    
    参数:
        time_value: 可以是字符串（如 "2025-12-30 04:29:35"）或数值类型
        
    返回:
        float: Unix时间戳（秒）
    """
    if isinstance(time_value, str):
        try:
            # 尝试解析常见的时间格式
            dt = datetime.strptime(time_value, "%Y-%m-%d %H:%M:%S")
            return dt.timestamp()
        except ValueError:
            # 如果格式不匹配，尝试其他常见格式
            for fmt in ["%Y-%m-%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"]:
                try:
                    dt = datetime.strptime(time_value, fmt)
                    return dt.timestamp()
                except ValueError:
                    continue
            # 如果所有格式都失败，尝试直接转换为浮点数
            return float(time_value)
    return float(time_value)'''

    convert_context_code = r'''def convert_context_time_to_timestamp(context):
    """统一转换context中所有传感器的Time列为时间戳
    
    该函数应在main_compute开头调用，将所有Time列从字符串格式转换为浮点数时间戳。
    转换后，监控逻辑中的所有时间计算都可以直接使用数值运算，无需再处理字符串转换。
    
    参数:
        context: 原始context字典，Time列可能是字符串格式
        
    返回:
        dict: 转换后的context，所有Time列都是浮点数时间戳数组
    """
    if not isinstance(context, dict) or not context:
        return {}

    def _iter_time(x):
        """将Time字段归一为可迭代的一维序列（兼容numpy 0维标量）。"""
        if x is None:
            return ()
        if isinstance(x, (list, tuple)):
            return x
        if isinstance(x, (str, int, float)):
            return (x,)
        if getattr(x, "ndim", None) == 0 and callable(getattr(x, "item", None)):
            try:
                return (x.item(),)
            except Exception:
                return (x,)
        if isinstance(x, dict):  # 避免把mapping当作序列迭代key
            return (x,)
        try:
            return list(x)
        except Exception:
            return (x,)

    def _to_ts(v):
        if v is None:
            return 0.0
        try:
            return float(parse_time_to_timestamp(v))
        except Exception:
            try:
                return float(v)
            except Exception:
                return 0.0

    converted_context = {}
    for sensor_name, sensor_data in context.items():
        if not isinstance(sensor_data, dict):
            converted_context[sensor_name] = sensor_data
            continue
        converted_sensor = dict(sensor_data)
        if "Time" in sensor_data:
            converted_sensor["Time"] = [_to_ts(t) for t in _iter_time(sensor_data.get("Time"))]
        converted_context[sensor_name] = converted_sensor
    return converted_context'''

    parts = [
        "import datetime",
        "",
        parse_time_code,
        "",
        convert_context_code,
        "",
    ]
    return "\n".join(parts)


TIME_CONVERTER_SNIPPET = _build_time_converter_snippet()


def _inject_time_converter_snippet(text: str) -> str:
    return text.replace("<<TIME_CONVERTER_SNIPPET>>", TIME_CONVERTER_SNIPPET)


# 默认配置
DEFAULT_ALERT_NAMES = {
    "random_forest": "随机森林异常检测",
    "isolation_forest": "孤立森林异常检测",
    "logistic_regression": "逻辑回归异常检测",
    "gradient_boost": "梯度提升异常检测",
    "adaboost": "AdaBoost异常检测",
    "svm": "支持向量机异常检测",
}

DEFAULT_DETECTION_TARGET = "检测数据异常模式"
DEFAULT_THRESHOLD = 0.5
DEFAULT_ALERT_LEVEL = "CL2"

TIANTONG_HARD_LIMITS = """
- 只能 `import xx`（禁止 `from xx import xxx`）
- 禁止导入或使用 loguru
- 禁用：print、os（包括任意包含"os"的字符串/变量/注释）、load、where、read、dump、create
- 任何变量、函数、类名、属性名、字符串内容以及**注释**都不得包含"os""create""loguru""load""where""read""dump"等违禁片段，需要使用其他语义表达（例如用 `duration` 替换 `cost`，事件构建函数建议命名为 `build_alarm_event`）
- 注释必须正面描述当前逻辑功能，严禁出现任何提及违禁词的表述（包括但不限于"修复：使用XX替代YY"、"避免使用XX"、"不使用XX改用YY"等）
- 无告警时返回 None
- 所有字符串拼接需满足天瞳安全规范，不得暴露系统路径信息
""".strip()

TIANTONG_FORBIDDEN_FUNCTIONS = """
【禁用函数】（包含违禁子串）
- statistics.kurtosis（含"os"）
- numpy.where / np.where（含"where"）
- pandas.DataFrame.where（含"where"）

【替代方案】
- 布尔掩码替代 np.where：
  result = np.where(cond, val_true, val_false)
  result = val_false.copy(); result[cond] = val_true
- 布尔掩码替代 df.where：
  df.where(cond, other)
  df_new = df.copy(); df_new[~cond] = other
"""

VECTOR_OPTIMIZATION_REQUIREMENTS = [
    "避免循环 I/O，统一收集内容后使用 `writelines` 批量写入",
    "使用 `yield` 生成器处理大数据，降低峰值内存占用",
    "使用 `multiprocessing` 并行 CPU 密集型任务",
    "使用 `ThreadPoolExecutor` 处理 I/O 密集任务",
    "使用 `asyncio` 协程调度大量 I/O 请求",
    "结合 `asyncio` + `aiofiles` 执行文件异步读写",
    "使用 `asyncio.Semaphore` 控制并发数量以防过载",
    "使用 `numpy` 批量处理数值运算",
    "使用 `itertools` 处理大数据流",
    "使用 `collections.deque` 替代 `list` 进行队列操作",
    "避免使用 `+` 进行字符串连接，统一改用 `''.join(...)`",
    "使用 f-string 替代 `format` 或字符串拼接",
    "使用 `str.translate` 替代多次 `str.replace`",
    "使用生成器表达式拼接大文本块",
    "使用 `collections.defaultdict` 处理字典默认值",
    "避免遍历字典查找值，构建反向索引提高查找效率",
    "使用 `Numba` 或 `Cython` 为热点代码加速",
]

VECTOR_OPTIMIZATION_SECTION = "\n".join(
    f"{idx}. {requirement}" for idx, requirement in enumerate(VECTOR_OPTIMIZATION_REQUIREMENTS, 1)
)

VECTOR_OPTIMIZATION_PATTERNS = """
- 数学运算：numpy数组广播（平方、线性组合、clip）
- 条件筛选：布尔掩码、`numpy.select`（禁用numpy.where）、`numpy.nonzero`、`numpy.diff`
- 统计窗口：`numpy.mean/std/convolve`、`numpy.lib.stride_tricks`（滑动窗口、异常检测）
- 归一化/分箱：`pandas.cut`、`numpy.clip`、`numpy.diff`
- 矩阵运算：矩阵乘法、`numpy.repeat`、`numpy.select`、`numpy.matmul`
- 分组聚合：`pandas.groupby`、`sort_values`、`corr`
- 状态编码：`numpy.vectorize`、`numpy.unique`、字典映射
- 时间序列：差分、`numpy.unique`、`numpy.lib.stride_tricks`（窗口指标、持续时长、峰谷）
- 数据解析：结构化数组、pandas批量处理（替代逐帧循环）
- 条件分类：布尔掩码组合、DataFrame掩码（筛选、填充、类型检查）
""".strip()


TIANTONG_FORBIDDEN_KEYWORDS = ["os", "print", "loguru", "load", "read", "dump", "create"]

TIANTONG_FORBIDDEN_MODELS = ["xgboost", "lightgbm", "catboost", "xgb", "lgb", "catb"]


TIANTONG_COMMON_CODE_RULES = """
【硬性技术约束】
1. 只能使用 `import xx` 形式导入，除 Python 标准库外仅允许：pandas、numpy、scipy、matplotlib、operator、itertools、pywt、statistics、openpyxl、tensorflow、xlrd、torch、keras、sklearn。
2. 禁止 `from xx import xxx`；禁止导入 sys 模块；禁止 `print`、`os`、`load`、`read`、`dump`、`create`、`loguru`、`where`，以及任何包含这些违禁片段的命名或字符串（变量、函数、类名、属性名、字符串内容与注释同样受限）。注释必须采用正面描述（说明"当前做什么"），严禁出现负面或修复性说明（如"修复：使用XX替代YY"、"避免使用XX"、"不使用XX改用YY"等提及违禁词的表述）。
3. 所有与“时间”“持续 N 秒”“最后 M 秒”等相关判断，必须使用输入 `context` 中的 `Time` 序列或样本索引推算，严禁使用系统真实时间（例如当前墙钟时间）、循环次数或纯计数器直接替代真实时间；差值、绝对值或阈值比较必须与输入描述逐字对齐.
4. 本文件与骨架中的所有示例/片段均为参照实现模板：只能用于对齐结构与写法，必须结合输入内容改写与优化，严禁照抄照搬（尤其是对齐/采样策略、窗口长度、阈值与状态机跳转）。**唯一例外**：`convert_context_time_to_timestamp` 允许且要求按骨架提供的示例实现原样使用，避免时间字符串与异常输入处理偏离。
5. 输入可能为空或结构异常：`convert_context_time_to_timestamp` 与 `preprocess_data` 必须对空值/非 `dict`/标量/0维数组等情况返回可继续执行的空结果，避免出现 `len() of unsized object` 等异常。

【事件记录要求（必须严格遵守）】
1. 必须 `import Event` 并使用 `Event.Event()` 构造告警；默认情况下，`build_alarm_event()`（或等价函数）需要为每个触发告警的传感器生成其“最高等级”的 `Event.Event()`，并以 `dict[str, Event.Event]` 形式返回（key 为传感器名/输入要求的编码映射）。无告警时返回空字典 `{}`。若输入内容明确说明了不同的输出形式（例如只返回全局最高事件等），则按输入要求调整。
2. 必须使用 `recording_alarm_map` 记录预警信息：
   - key：传感器名称（例如 "slat1inboard"）
   - value：告警信息字典，必须包含：
     - event_rank：事件等级（如 "CL1"、"CL2"）
     - event_desc：告警描述
     - event_conds：触发条件文本（用于可解释性记录，如“num1计数大于20”）
     - event_time：事件触发时间戳（首次满足条件的时间戳）
3. 告警优先级：CL2 > CL1（可扩展 CL3 等更高等级）；同一传感器只保留最高等级告警。若低等级已记录，后续触发更高等级必须覆盖；反之不可降级覆盖。
""".strip()

TIANTONG_MONITOR_SKELETON = """
【监控脚本骨架】
本骨架内**所有示例代码仅供参考**，必须结合输入内容改写与优化；**严禁保留未被实际逻辑调用的辅助类或函数**（如未使用的 Counter/Timer/calculate_initial_values 等必须删除）.
0. 输入数据（固定格式）：
   - 输入参数为 `context`，类型为 `dict`，每个字段为对应参数/传感器的采样数据。
   - 每个参数/传感器的采样数据包含 `Value`（值列表）和 `Time`（时间列表），且二者长度一致。
   - **重要**：原始 `Time` 可能是时间字符串（如 "2026-01-20 00:54:22"）。必须在 `main_compute` 开头调用 `convert_context_time_to_timestamp(context)`（内部使用 `parse_time_to_timestamp` 解析字符串）统一转为浮点数时间戳；`preprocess_data` 只处理数值时间戳，不再做字符串解析。
   - **严格要求**：`convert_context_time_to_timestamp` 必须严格按下述示例实现原样使用；不要改写为 `pandas.to_datetime` 等实现，也不要对 `Time` 直接使用 `len()` 或用 `Time[0]` 做类型分支判断。
```python
<<TIME_CONVERTER_SNIPPET>>
```
1. 数据对齐/重采样（决策顺序）：
   - 若输入内容**明确要求**对齐基准/目标频率/补点规则/插值或保持策略（例如 1Hz→8Hz、补点取下一有效采样点值 next-value hold、固定步长 dt、指定基准传感器等），必须严格按输入要求实现。
   - 若输入内容**未提及**采样/对齐/重采样：默认认为输入数据已对齐，`preprocess_data` 只做校验与类型转换，不做对齐/重采样。
   - 采样补点样例：若输入明确要求“升采样后中间时刻取**下一有效采样点的值**（向未来对齐 / next-value hold / 后向填充）”，必须实现该规则而非线性插值。示例：`FLAP_HDL_POS` 1Hz，10s=1、11s=0；为满足 8Hz 监控，补 10.125/10.25/10.375/10.5/10.625/10.8/10.975 均取 0（与 11s 一致）。
```python
@staticmethod
def _to_1d_float_array(x):
    \"\"\"
    统一转换为1维浮点数组，处理标量/0维数组/None等异常输入。
    - None → 空数组
    - 标量/0维数组 → 长度为1的数组
    - list/ndarray → 按float转换
    \"\"\"
    if x is None:
        return numpy.array([], dtype=float)
    arr = numpy.asarray(x, dtype=float)
    if arr.ndim == 0:
        return numpy.array([float(arr)], dtype=float)
    return arr

def preprocess_data(self, context):
    # 注意：context中的Time列已在main_compute中通过convert_context_time_to_timestamp()转换为浮点数时间戳
    # 下面的基准选择与重采样方法仅是"参考样例"，实际生成代码时应按输入要求选择：
    # - 基准时间轴：最低频 / 最高频 / 指定传感器 
    # - 重采样：相邻有效时刻线性差分/线性插值（linear_diff）或输入要求的方法

    sensor_frequencies = {}
    # loop_reason: 需要逐个传感器计算采样频率以选择基准时间轴
    for name, sensor in context.items():
        time_data = sensor.get("Time")
        value_data = sensor.get("Value")
        # 使用_to_1d_float_array统一处理，避免len()对标量/None报错
        time_arr = self._to_1d_float_array(time_data)
        value_arr = self._to_1d_float_array(value_data)
        # 标量或长度不足的数据不参与基准时间轴建立
        if time_arr.size < 2 or time_arr.size != value_arr.size:
            continue
        time_span = time_arr[-1] - time_arr[0]
        freq = time_arr.size / time_span if time_span > 0 else 0
        sensor_frequencies[name] = freq
    if not sensor_frequencies:
        raise ValueError("无法推断采样频率")

    # 默认以最低频率传感器时间轴作为基准，具体参考输入要求调整代码具体实现
    base_sensor = min(sensor_frequencies, key=sensor_frequencies.get)
    base_time = self._to_1d_float_array(context[base_sensor]["Time"])
    self.delta_t = float(numpy.mean(numpy.diff(base_time)))

    aligned_data = {"Time": base_time}
    # loop_reason: 需要逐个传感器进行时间对齐和重采样
    for name, sensor in context.items():
        time_data = sensor.get("Time")
        value_data = sensor.get("Value")
        time_arr = self._to_1d_float_array(time_data)
        value_arr = self._to_1d_float_array(value_data)
        if time_arr.size < 2 or time_arr.size != value_arr.size:
            fallback = float(value_arr[-1]) if value_arr.size > 0 else 0.0
            aligned_data[name] = numpy.full(base_time.size, fallback, dtype=float)
            continue

        # 基准传感器无需插值：直接复用其原始 Value（与 base_time 同长度同索引）
        if name == base_sensor:
            aligned_data[name] = value_arr
            continue

        # 参考：linear_diff（相邻有效时刻线性差分/线性插值）
        # numpy.interp 本质就是用相邻采样点做线性插值，超出范围默认使用边界值（可按输入要求改为 nan/0 等）
        aligned_data[name] = numpy.interp(base_time, time_arr, value_arr)

    self.aligned_data = aligned_data
    return aligned_data, base_time.size
```
1. 可保留 `Counter`、`Timer` 等辅助状态类，接口与示例一致，可按需扩展。
2. `class NHMonitor` 是唯一主类，需包含：
   - `__init__`：初始化 `recording_alarm_map`、所有计时/计数器以及额外状态变量。
   - `check_<sensor>`：针对传感器或支线的检查方法，内部引用共享状态，必须落实对应阈值、计时、计数逻辑。
   - `process_data`：遍历对齐后的时间轴，在每个采样点按流程图/入口条件/状态机调度对应分支（并行分支同时评估，互斥分支按输入优先级）；**不是所有分支都必须每次调用**，但任何被输入要求门控到的分支都不能被遗漏。
   - `build_alarm_event`：默认基于 `recording_alarm_map` 为**每个传感器**构造其最高等级告警的 `Event.Event()`，并返回 `dict[str, Event.Event]`（key 为传感器名/输入要求的编码映射）；若输入对输出形式另有明确说明，则按输入要求调整。
3. `main_compute(context)`：唯一入口，签名固定为 `def main_compute(context)`，流程如下：
   - **首个可执行语句必须为** `context = convert_context_time_to_timestamp(context)`：将所有 `Time` 从字符串/标量/0维数组归一为可迭代的一维时间戳序列；不要添加 `if not context: return None` 之类的空输入分支（空输入由 `convert_context_time_to_timestamp` 与 `preprocess_data` 兜底）；禁止在此处或后续逻辑中对 `Time` 直接 `len()`。
   - 实例化 `NHMonitor`，调用 `process_data(context)` 和 `build_alarm_event()`（或等价命名）

【recording_alarm_map 与 Event 使用示例（仅供参考）】
- 需引用 Event 库：必须 `import Event`
- `recording_alarm_map`：每个传感器保留其所有等级告警
- `build_alarm_event`：默认为每个传感器构造对应 `Event.Event()` 并返回 `dict[str, Event.Event]`（不丢弃其他传感器告警；若输入另有说明则按输入调整）

```python
def build_alarm_event(self):
        events = {}
        for sensor_name, alarm_info in self.recording_alarm_map.items():
            event = Event.Event()
            event.time = alarm_info.get("event_time", 0)
            event.eventRank = alarm_info.get("event_rank", "CL1")
            event.attr = {
                "sensor": sensor_name,
                "description": alarm_info.get("event_desc", ""),
                "conds": alarm_info.get("event_conds", ""),
            }
            events[sensor_name] = event
        return events
```
4. 计时逻辑：条件首次满足时启动计时，到达 timeout 或条件恢复后进行 reset。
5. 计数逻辑：满足条件则 `increment`，不满足立即 `reset`；达到阈值时写入 `recording_alarm_map` 并跳出当次检测循环，但整段监控在后续数据帧中仍需继续循环检查，保证告警可重复触发。
6. 默认以流式方式处理 `context`：`process_data` 必须在每条数据记录上**按流程图/入口条件/状态机**调度分支评估（并行分支均需评估，互斥分支按优先级选择）；除非输入明确写明“触发一次即停止”，否则告警触发后只能在当前分支内 `return` 或复位，禁止 `break` 全局循环；初始/持续/异常/恢复等多阶段告警都要在每次循环重新判定，禁止依赖一次性布尔开关跳过应评估的分支。
7. 计数/计时实现可以参考下述示例（需结合实际传感器字段增减属性）：
```python
class Counter:
    def __init__(self):
        self.count = 0
        self.start_index = None

    def increment(self, current_index: int):
        if self.start_index is None:
            self.start_index = current_index
        self.count += 1

    def reset(self):
        self.count = 0
        self.start_index = None

class Timer:
    def __init__(self, timeout: float = 60):
        self.start_time = None
        self.timeout = timeout

    def start(self, time: float):
        if self.start_time is None:
            self.start_time = time

    def check(self, current_time: float, timeout: float = 60) -> bool:
        if self.start_time is None:
            return False
        timeout = timeout or self.timeout
        return current_time - self.start_time >= timeout

    def reset(self):
        self.start_time = None
```
   编写监控逻辑时，可在此基础上补充额外属性（如自适应窗口、传感器名等），并确保 `current_index`、`current_time` 都来自输入 `context` 的采样数据。
8. 每条监控分支的 `last_check_timestamp`、Timer、Counter 及先决条件状态都必须存放在 `NHMonitor` 实例属性中；不同告警间不可共享同一个时间引用或先决状态，避免出现参数覆盖或链路之间的触发条件混淆。
9. 所有监控流程在未满足自身“开始/先决条件”时必须立即返回，禁止在条件之外执行阈值或计时逻辑；每条 `check_` 都要显式判断先决条件后再继续后续流程。
10. 分支入口判定与并行/互斥语义（必须在代码里落地）：
   - 每个分支在入口处必须先判断其“开始/先决条件”，再执行计时/计数/窗口；禁止只定义 Timer/Counter/状态但不在对应分支内启动/递增/迁移。
   - 分支入口条件必须**完整实现且精确对应**（含 AND/OR/括号/比较符号/差值方向/单位/嵌套逻辑）：例如输入写明“条件7：(A>1 或 B>1) 且 C=0”，必须实现为 `(A>1 or B>1) and C==0`，严禁简化为 `A>1 and C==0` 或省略括号；所有复合条件必须逐字逐项还原，禁止主观判定“不重要”而丢弃。
   - 若输入提到 `FLAP_HDL_POS` 等传感器参与分支选择/门控（而非仅用于后续阈值判断），必须用于分支入口判定或状态迁移；禁止在生成代码中忽略。
   - 必须将输入中出现的“条件编号/门控条件”（如 条件7、条件8…）显式落为 `cond7/cond8/...` 变量（或等价函数），并在 `process_data` 的**分支调度**与对应 `check_` 入口复用；禁止只在某个 check_ 里零散写条件，导致分支选择/调度层面漏判。
   - 需要在 `process_data` 按流程图/门控条件实现“何时评估哪条分支（并行/互斥/顺序/回环）”。若输入内容**明确包含**“分支评估后的最终/后置条件检查节点”（如 `N21<20` 且 `N22<20`），则必须在指定分支评估之后执行该后置检查（可实现为独立 `check_final_gate`），且其入口条件需与该 case/分支绑定，避免被遗漏或被误当作全局；若输入未提及此类节点，则不强制要求实现该后置检查。
   - 必须明确不同分支是否允许同时满足：若输入允许并行或未明确互斥，则用独立 `if` 或独立 `check_` 并行评估，禁止用 `elif` 造成互斥；仅当输入明确互斥时才允许 `if/elif`，并显式写出优先级（例如按告警等级或输入给定顺序）。
11. 计时器与状态必须真的启动（避免“定义了但不启动/状态C不迁移”）：
   - 对每个分支：条件第一次成立时必须 `timer.start(current_time)` 并更新该分支状态（例如状态 A/B/C）；条件不成立必须立即 `timer.reset()` 并清理该分支状态（除非输入明确要求保持状态，按输入实现）。
   - 若输入存在特定 case 的状态（例如“状态 C”），必须在进入/退出该 case 时显式更新 `self.state`（或等价变量）与对应 Timer/Counter，禁止只定义 enum/常量但不发生状态迁移。
12. 分支计数隔离（按传感器/分支区分，禁止串扰）：
   - 若同一计数逻辑用于多个传感器，必须按传感器分别计数（例如 `counter_map[sensor_name]`），禁止不同传感器共用同一个 Counter 导致计数串扰。
   - 写入 `recording_alarm_map` 时 key 必须是传感器名（或输入要求的编码映射），并确保不同传感器的计数/计时互不影响；`build_alarm_event` 负责从该传感器记录中挑选其最高等级告警输出。
13. 阈值-传感器-分支一致性（防止串线）：对每个分支/节点必须明确“传感器/衍生量 → 阈值/判断条件 → 告警/跳转”，并在代码中严格按映射实现；禁止把 A 分支阈值套到 B 分支传感器上，或把差值方向/单位/比较符号写反（尤其是左右/内外/1/2 等相似字段）。
14. 连续 25 秒窗口示例：若描述写明"开始检测后维护 25 秒滑动窗口，窗口内每秒都满足条件则告警"，必须在对应链路实现中使用或等价封装下述逻辑（`indices` 为满足阈值的采样索引，`time_arr` 来自该传感器的 `Time` 序列且**已转换为时间戳浮点数数组**），并在 `check_` 中显式处理返回值：
```python
def check_continuous_duration(self, indices, time_arr, required_duration=25):
    indices = numpy.asarray(indices, dtype=int)
    if indices.ndim == 0 or indices.size == 0:
        return False, None, None
    time_arr = numpy.asarray(time_arr, dtype=float)
    diff_indices = numpy.diff(indices)
    break_pos = numpy.nonzero(diff_indices > 1)[0]
    seg_start_pos = numpy.concatenate(([0], break_pos + 1))
    seg_end_pos = numpy.concatenate((break_pos, [indices.size - 1]))
    seg_start_idx = indices[seg_start_pos]
    seg_end_idx = indices[seg_end_pos]
    durations = time_arr[seg_end_idx] - time_arr[seg_start_idx]
    hit = numpy.nonzero(durations >= required_duration)[0]
    if hit.size == 0:
        return False, None, None
    first = int(hit[0])
    return True, int(seg_start_idx[first]), int(seg_end_idx[first])
   ```
15. (T1+T2)=180 秒窗口示例：若描述要求“稳定 180 秒窗口内最后 5 秒的均值”初始化变量，必须在对应链路实现中调用或等价封装下述函数，并根据返回结果更新初始量（`time_arr`、`oil_qty1_arr`、`oil_qty2_arr` 为时间与数值序列）：
```python
def calculate_initial_values(self, time_arr, oil_qty1_arr, oil_qty2_arr):
    if not self.stable_condition_met or self.initial_values_calculated:
        return
    current_time = time_arr[-1]
    window_start = current_time - 180
    window_end = current_time
    window_mask = (time_arr >= window_start) & (time_arr <= window_end)
    window_indices = numpy.nonzero(window_mask)[0]
    if window_indices.size < 180:
        return
    last_5s_start = window_end - 5
    last_5s_end = window_end
    last_5s_mask = (time_arr >= last_5s_start) & (time_arr <= last_5s_end)
    last_5s_indices = numpy.nonzero(last_5s_mask)[0]
    if last_5s_indices.size < 3:
        return
    self.OIQ1_0 = numpy.mean(oil_qty1_arr[last_5s_indices])
    self.OIQ2_0 = numpy.mean(oil_qty2_arr[last_5s_indices])
    self.delta_OIQ_0 = self.OIQ1_0 - self.OIQ2_0
    self.initial_values_calculated = True
   ```
16. 周期窗口执行示例：所有监控链路都必须在每个采样点实时检测，并在达到 `samples_per_period = round(Ts / Δt)` 时对最近一个周期窗口做连续性复判，示例：
```python
def handle_initial_monitoring_state(self, aligned_data, current_index, current_time):
    # 初始告警监控：逐点检测 + 周期窗口复判
    data_point = {{key: aligned_data[key][current_index] for key in aligned_data}}
    alarm_type = self.check_initial_alarm_condition(data_point)

    if not alarm_type:
        self.initial_alarm_counter.reset()
        self.state = MonitorState.IDLE
        self.T3_timer.reset()
        return

    # 逐点更新连续时长
    self.initial_alarm_counter.increment(current_index, current_time)
    duration = self.initial_alarm_counter.get_duration(current_time)

    samples_per_period = round(self.T3 / self.delta_t)
    if current_index - self.last_check_index_initial >= samples_per_period:
        self.last_check_index_initial = current_index
        window_start = max(0, current_index - samples_per_period + 1)
        window_slice = {{key: self.aligned_data[key][window_start:current_index + 1] for key in self.aligned_data}}
        required_consecutive = round(self.N_duration / self.delta_t)

        alarm_results = self.check_initial_alarm_vectorized(window_slice)
        if self._check_consecutive_alarm(alarm_results, "LOIQ_LOW_4010", required_consecutive):
            self.recording_alarm_map["4010"] = {"text": "LOIQ LOW", "time": current_time}
            self.initial_alarm_counter.reset()
            self.state = MonitorState.CONTINUOUS_MONITORING
            self.last_check_index_continuous = current_index
            self.T4_timer.start(current_time, current_index)
        elif self._check_consecutive_alarm(alarm_results, "ROIQ_LOW_4020", required_consecutive):
            self.recording_alarm_map["4020"] = {"text": "ROIQ LOW", "time": current_time}
            self.initial_alarm_counter.reset()
            self.state = MonitorState.CONTINUOUS_MONITORING
            self.last_check_index_continuous = current_index
            self.T4_timer.start(current_time, current_index)
    elif duration >= self.N_duration and self._check_consecutive_alarm(
        self.initial_alarm_counter.history_labels,
        alarm_type,
        round(self.N_duration / self.delta_t),
    ):
        code = "4010" if alarm_type == "LOIQ_LOW_4010" else "4020"
        self.recording_alarm_map[code] = {"text": "LOIQ LOW" if code == "4010" else "ROIQ LOW", "time": current_time}
        self.initial_alarm_counter.reset()
        self.state = MonitorState.CONTINUOUS_MONITORING
        self.last_check_index_continuous = current_index
        self.T4_timer.start(current_time, current_index)

def _check_consecutive_alarm(self, alarm_results, alarm_type, required_consecutive):
    arr = numpy.asarray(alarm_results, dtype=object)
    mask = (arr == alarm_type)
    if mask.size == 0:
        return False
    if required_consecutive <= 1:
        return bool(numpy.any(mask))
    diff = numpy.diff(mask.astype(int))
    starts = numpy.nonzero(diff == 1)[0] + 1
    ends = numpy.nonzero(diff == -1)[0] + 1
    if bool(mask[0]):
        starts = numpy.concatenate(([0], starts))
    if bool(mask[-1]):
        ends = numpy.concatenate((ends, [mask.size]))
    if starts.size == 0 or ends.size == 0:
        return False
    run_lengths = ends - starts
    return bool(numpy.any(run_lengths >= required_consecutive))
```
17. 状态机链路示例：当需求包含“等待启动→稳定→初始化→持续监控”等阶段的转变时，实现显式状态机，并在 `process_data` 中基于统一时间轴逐样本驱动状态流转，例如：
```python
import enum

class MonitorState(enum.Enum):
    IDLE = "idle"
    WAITING_START = "waiting_start"
    WAITING_STABLE = "waiting_stable"
    CALCULATING_INITIAL = "calculating_initial"
    MONITORING_INITIAL = "monitoring_initial"
    MONITORING_CONTINUOUS = "monitoring_continuous"

class NHMonitor:
    def __init__(self):
        self.state = MonitorState.IDLE
        self.monitor_start_time = None
        self.monitor_start_index = None
        self.stable_time = None
        self.stable_index = None
        self.initial_calc_time = None
        self.initial_calc_index = None

    def process_data(self, context):
        aligned_data, data_length = self.preprocess_data(context)
        # 说明：该循环通常不可等价向量化：状态机迁移、Timer/Counter 启停与告警记录都依赖“上一时刻状态/首次触发时刻”，
        for i in range(data_length):
            current_time = aligned_data["Time"][i]
            if self.state == MonitorState.IDLE:
                self.handle_idle_state(aligned_data, i, current_time)
            elif self.state == MonitorState.WAITING_START:
                self.handle_waiting_start_state(aligned_data, i, current_time)
            elif self.state == MonitorState.WAITING_STABLE:
                self.handle_waiting_stable_state(aligned_data, i, current_time)
            elif self.state == MonitorState.CALCULATING_INITIAL:
                self.handle_calculating_initial_state(aligned_data, i, current_time)
            elif self.state == MonitorState.MONITORING_INITIAL:
                self.handle_monitoring_initial_state(aligned_data, i, current_time)
            elif self.state == MonitorState.MONITORING_CONTINUOUS:
                self.handle_monitoring_continuous_state(aligned_data, i, current_time)

    def transition_to_state(self, new_state, index, time):
        self.state = new_state
        if new_state == MonitorState.WAITING_START:
            self.monitor_start_index = index
            self.monitor_start_time = time
```
""".strip()

_TIANTONG_NATURAL_LANGUAGE_PROMPT = """
你是天瞳监控系统的资深算法工程师，请将下方自然语言描述转换为符合天瞳规范的监控脚本。

【自然语言输入】
```
{source_content}
```

【思考要点（按序执行）】
0. **监控资产清单**：罗列所有传感器、衍生变量、计时/计数器、状态位及其初始值，并标记是否需要平滑、窗口或连续时长；若输入描述包含“采样策略/对齐策略/插值/差分/固定步长/补点/选基准传感器”等要求，必须抽取并在生成代码中（尤其是 `preprocess_data`）按输入要求实现；若未提及则默认输入已对齐，不做对齐/重采样。
   若描述存在“周期 + 连续时间”组合，仅记录周期与窗口参数，并明确后续必须调用或封装 `check_continuous_duration`；若出现“(T1+T2)=180 秒窗口取最后 5 秒均值”等初值需求，记录相关传感器并在实现中调用或封装 `calculate_initial_values`。
1. **节点拓扑映射（逻辑零丢失）**：将自然语言描述拆解为节点/链路表，写明节点类型、输入/输出条件及流向；**必须逐字保留所有复合逻辑**（AND/OR/括号/嵌套），严禁以“简化/优化”为名省略任何子条件或改变判断结构；若文本未明确指出但根据语义推导存在隐含节点，需补齐并记录。
2. **流程与多级并行**：明确初始/持续/异常等多级依赖与回环跳转，指出哪些链路并行、哪些依赖 C/T1/T2/T3 等状态，确保在 `process_data` 中保持原拓扑顺序且禁止嵌套执行。若描述中出现“正常监控”与“异常告警”等并行链路，需分别实现独立的 `check_normal` 与 `check_abnormal`（或等价命名），互不作为对方的先决条件。
3. **时间触发与窗口**：说明每条链路何时开始监控、何时 reset，以及涉及的“每 N 秒检查”“最后 M 秒”“持续 T 秒”等判断如何依赖 `row["Time"]`；Timer/Counter 只能在先决条件满足后启动，失效即刻复位，并记录所需的 `last_check_timestamp`。
4. **平滑/缓存/命名**：整理所有平滑、滑窗、次极值、稳定采样逻辑，规划缓冲区大小与更新策略，保持变量命名与描述一致且遵守 ASCII 约束，避免链路之间共享状态。
5. **告警编码与复判**：列出每条告警的编码、等级、文案与触发频率，沿输入时间轴计算数据点之间的索引，确保同一告警可重复触发；逐条核对阈值公式（如 `<5℃`、`abs(x-y)`、比例）与单位，避免偷换比较符号或顺序。

【生成要求】
1. 严格遵守 `{common_rules}` 与 `{monitor_skeleton}`。
2. 必须落实“思考要点”中拆解的所有节点/链路：每个节点独立落入 `check_` 方法，并在 `process_data` 中按原拓扑顺序持续执行；并行链路互不嵌套，告警触发后仍需在后续样本中复判；**复合条件必须与输入描述在数学/逻辑上严格等价**，严禁省略子项或简化表达式。
3. `process_data` 在每个采样点都要依据 `samples_per_period = round(Ts / Δt)` 维护最近一个周期的窗口，所有监控阶段（初始/稳定/异常等）都必须像异常监控一样进行逐点窗口评估，而非仅在异常链路中启用；逐点判断可通过 `data_point = {{key: aligned_data[key][current_index] for key in aligned_data}}` 构造当前样本输入，窗口切片需使用 `window_slice = {{key: aligned_data[key][window_start:current_index+1] for key in aligned_data}}` 或等价写法，连续判断可调用 `_check_consecutive_condition/_alarm`。
4. 每条链路进入任何阈值或窗口判断前都要检查自身先决条件，并使用独立的 `last_check_timestamp`、Timer、Counter 与缓冲区；所有时间相关逻辑依赖 `row["Time"]`。若输入对齐/采样策略明确要求“升采样补点取下一有效采样点值”等规则，必须在 `preprocess_data` 中按该规则实现（例如对每个基准时间点选择右侧最近采样点值），禁止擅自改为线性插值；周期触发与连续时长判断必须调用或封装 `check_continuous_duration`；若描述了“(T1+T2)=180 秒窗口取最后 5 秒均值”，需直接调用或封装 `calculate_initial_values` 来获取初值，禁止以“累计次数”或手写片段替代这些函数。
5. 按原描述实现全部平滑/窗口/次极值/稳定采样逻辑，变量命名与原文保持一致且无中文字符。
6. 多阶段与并行流程（初始→持续→异常、CL1/CL2 等）必须按原定义切换，确保并行链路互不阻塞，告警触发后仍继续在后续样本中复判；所有涉及“连续 T 秒”判断的链路都要在代码中显式调用或封装 `check_continuous_duration`，涉及“(T1+T2)=180 秒窗口 + 最后 5 秒均值”初始化的链路需调用或封装 `calculate_initial_values` 并妥善缓存结果。
7. 支持多次或周期性告警：基于 `row["Time"]` 控制采样频率、计算持续时间，并在 `recording_alarm_map` 中按描述写入 4030/4031 等编码。
8. **清理僵尸代码**：最终输出前，必须检查并删除所有**未被实际调用**的辅助函数、类或变量（例如骨架提供的 `check_continuous_duration` 或 `calculate_initial_values` 若未在你的逻辑中被使用，必须移除，不得保留）；保持代码整洁，只保留业务必须的逻辑。
9. 输出前执行自检：通用自检规则见 `{monitor_skeleton}`（分支入口/并行互斥、Timer/Counter 启动与隔离、阈值-传感器一致性等）；如发现遗漏或共享状态，先修复再完成输出。

【输出】
- 输出最终 Python 源码，注释应正面描述代码逻辑功能，严禁出现"修复：XXX"、"避免使用XXX"、"替代XXX"等提及违禁词的表述。
""".strip()

_TIANTONG_MERMAID_PROMPT = """
你是天瞳监控系统的流程解析专家，请阅读下方 Mermaid 流程图，保持节点拓扑、条件分支与告警顺序，生成天瞳规范脚本。

【Mermaid 流程】
```
{source_content}
```

【解析步骤】
0. **全量清单**：统计流程图涉及的全部传感器、状态变量、计时/计数器及初值，标注平滑/窗口/连续时长需求，便于在实现阶段统一调用或封装 `check_continuous_duration`；若流程/文本中包含“采样策略/对齐策略/插值/差分/固定步长/补点/基准传感器”等要求，必须抽取并在生成代码中（尤其是 `preprocess_data`）按输入要求落地实现；若未提及则默认输入已对齐，不做对齐/重采样。若描述包含“(T1+T2)=180 秒窗口 + 最后 5 秒均值”初始化，记录相关传感器并在实现中引用 `calculate_initial_values`。
1. **节点拆解**：按拓扑顺序列出节点类型、先决条件、触发/下一节点；共享传感器的节点也要拆分出独立的先决状态，防止混用；所有节点的监控条件、阈值与跳转必须与 Mermaid 描述逐条对应，禁止擅自新增或删减。
2. **并行与多级**：标注正常/异常、初始/持续/异常等并行链路及其依赖，记录需要回环或复位的节点，确保后续每条支线都有独立的 `check_` 与状态。
   若流程图中出现“正常监控”与“异常告警”等并行链路，需分别实现独立的 `check_normal` 与 `check_abnormal`（或等价命名），互不作为对方的先决条件。
3. **时间/频率/平滑要点**：总结每条链路的周期、窗口、平滑或次极值信息；所有“每 N 秒检查”“连续 T 秒”都必须基于 `row["Time"]` 与独立的 `last_check_timestamp`/Timer，并在代码中调用或等价封装 `check_continuous_duration` 来验证连续窗口。
4. **完整性核对**：确认所有节点/边都已列出，变量命名与流程图一致（含中文字符清洗），且没有遗漏平滑或流程控制逻辑；通用自检规则见 `{monitor_skeleton}`。
5. **多次告警**：记录每次告警的编码、等级、输出文本与触发频率，规划对应的 Timer/Counter/FSM，以保证重复告警可以被完整触发。

【生成要求】
0. 遵守 `{common_rules}` + `{monitor_skeleton}`，完整覆盖流程图中的所有节点与传感器。
1. 每个节点落入独立 `check_`，在 `process_data` 中按原拓扑持续执行；并行链路互不嵌套，告警触发后仍需在后续样本中复判；所有监控条件与阈值必须严格依据 Mermaid 文本实现，并按照图中描述的频率持续检查，不得新增、删减或重排。
2. `process_data` 必须逐样本维护“最近一个周期”的窗口：任一链路若描述“每 Ts 秒”“连续 T 秒”，都需计算 `samples_per_period = round(Ts / Δt)`、`required_points = round(T / Δt)`，先用 `data_point = {{key: aligned_data[key][current_index] for key in aligned_data}}` 做实时判定，再提取 `window_slice = {{key: aligned_data[key][window_start:current_index+1] for key in aligned_data}}` 并调用 `_check_consecutive_condition/_alarm`；禁止仅在异常链路才执行窗口化。
3. 所有 `check_` 先判先决条件，再执行阈值/计时/窗口；周期控制依赖独立 `last_check_timestamp`/`last_check_index`，连续窗口依赖 `row["Time"]` 且必须调用或封装 `check_continuous_duration` 实现；除非输入明确说明“触发一次即可停止”，所有节点都要按描述的频率在整个数据流中重复执行检查。
4. 平滑、窗口、次极值、稳定采样等逻辑按流程图逐条实现，变量命名输出前需进行中文清洗。
5. 多级/多次告警需维护独立的 Timer/Counter/编码映射，确保 CL1/CL2、4030/4031 等逻辑按图执行并可重复触发。
6. **清理僵尸代码**：最终输出前，必须检查并删除所有**未被实际调用**的辅助函数、类或变量（例如骨架提供的 `check_continuous_duration` 或 `calculate_initial_values` 若未在你的逻辑中被使用，必须移除，不得保留）；保持代码整洁。
7. 输出前自检：核对所有节点、传感器数量、门限与全局分支、阈值、时间控制、跳转与 `last_check_timestamp` 更新是否与流程一致，同时确认每个“连续 T 秒”判断都调用或封装 `check_continuous_duration` 并正确处理其返回值；若发现问题，先修复再输出。


【输出】
- 输出最终 Python 代码，注释应正面描述代码逻辑功能，严禁出现"修复：XXX"、"避免使用XXX"、"替代XXX"等提及违禁词的表述。
""".strip()

_TIANTONG_STANDARD_PY_PROMPT = """
你是天瞳监控系统的代码重构专家，请阅读下方已有的 Python 监控脚本，将其重写为满足天瞳规范的版本且语义不变。

【原始 Python 脚本】
```
{source_content}
```

【重构要点】
0. **输入与状态对齐**：梳理所有传感器、衍生量、计时/计数器、状态变量及初值，标注平滑/窗口/连续时长需求；若原脚本或注释中存在采样/对齐/插值/差分/固定步长等策略，必须保留并在 `preprocess_data` 中显式实现；若未提及则默认输入已对齐，不新增对齐/重采样。并记录需要调用或封装 `check_continuous_duration` 的链路。
1. **节点拓扑复刻（逻辑零丢失）**：按原脚本逻辑顺序列出全部节点/链路，确保与原实现一一对应；**原脚本中所有判断逻辑（AND/OR/嵌套/比较符）必须在新代码中逐字复刻**，严禁以“代码清理/优化”为名合并、删除或简化任何校验逻辑（即使看起来是冗余的）。
2. **并行与多级流程**：保留原脚本中的正常/异常、初始/持续/异常等并行结构，描述其回环与复位方式，确保每条链路拥有独立状态机。若原脚本存在“正常监控”与“异常告警”等并行链路，需分别实现独立的 `check_normal` 与 `check_abnormal`（或等价命名），互不作为对方的先决条件。
3. **时间分层**：拆分“周期触发”与“连续时长”，记录周期长度与窗口参数，并必须调用或封装 `check_continuous_duration` 实现；所有 `row["Time"]` 相关逻辑需明确依赖输入时间轴，Timer/Counter 仅在先决条件满足后启动并在失效时复位。
4. **平滑/缓存与命名**：规划平滑缓冲区、滑窗、稳定采样、次极值等所需的数据结构，并在 `__init__` 中初始化；变量命名与原脚本保持一致且无中文字符。
5. **多次告警与复判**：整理 4030/4031、CL1/CL2 等多次或升级告警的编码、文案与触发频率，确保 `recording_alarm_map` 写入顺序与原脚本一致并支持重复触发。

【生成要求】
0. 转换结果将逐条对比原脚本，必须完整还原全部传感器、节点与监控链路；**逻辑表达式必须与原脚本数学等价**，禁止任何形式的逻辑简化。
1. 严格遵守 `{common_rules}` 与 `{monitor_skeleton}`，`process_data` 的执行顺序需与重构要点中列出的拓扑一致并按照指定频率持续循环。
2. 所有在“重构要点”中拆解的节点必须落实为独立 `check_`，并在 `process_data` 中保持原拓扑顺序；并行链路互不嵌套，告警触发后仍需在后续样本中复判，且所有链路都要像异常监控一样在每个数据点维护“最近一个周期”的窗口。
3. 各 `check_` 独立维护先决条件、`last_check_timestamp`、`last_check_index`、Timer、Counter 与缓冲区；周期触发与连续时长均基于 `row["Time"]` 实现，并必须调用或封装 `check_continuous_duration`；逐点判断需通过 `data_point = {{key: aligned_data[key][current_index] for key in aligned_data}}` 获取当前样本，窗口切片必须使用 `window_slice = {{key: aligned_data[key][window_start:current_index+1] for key in aligned_data}}` 等写法。
4. 平滑、窗口、次极值、稳定采样和变量命名需与原脚本一致且无中文字符；所有“连续 T 秒”判断调用或封装 `check_continuous_duration`，`recording_alarm_map` 的写入顺序与优先级保持原样。
5. 多级/多次告警需具备独立的 Timer/Counter/编码映射，确保 CL1/CL2、4030/4031 等逻辑按原脚本重复触发。
6. **清理僵尸代码**：最终输出前，必须检查并删除所有**未被实际调用**的辅助函数、类或变量（例如骨架提供的 `check_continuous_duration` 或 `calculate_initial_values` 若未在你的逻辑中被使用，必须移除，不得保留）；保持代码整洁。
7. 输出前进行“逻辑自检”：通用自检规则见 `{monitor_skeleton}`（分支入口/并行互斥、Timer/Counter 启动与隔离、阈值-传感器一致性等），并额外对照原脚本逐条核对关键阈值/时间控制/跳转路径；如有遗漏或共享状态必须先修复再输出。

【输出】
- 输出最终 Python 代码，注释应正面描述代码逻辑功能，严禁出现"修复：XXX"、"避免使用XXX"、"替代XXX"等提及违禁词的表述。
""".strip()


def build_tiantong_natural_language_prompt(source_content: str) -> str:
    """生成自然语言输入对应的提示词。"""
    return _TIANTONG_NATURAL_LANGUAGE_PROMPT.format(
        source_content=source_content,
        common_rules=TIANTONG_COMMON_CODE_RULES,
        monitor_skeleton=_inject_time_converter_snippet(TIANTONG_MONITOR_SKELETON),
    )


def build_tiantong_mermaid_prompt(source_content: str) -> str:
    """生成 Mermaid 输入对应的提示词。"""
    return _TIANTONG_MERMAID_PROMPT.format(
        source_content=source_content,
        common_rules=TIANTONG_COMMON_CODE_RULES,
        monitor_skeleton=_inject_time_converter_snippet(TIANTONG_MONITOR_SKELETON),
    )


def build_tiantong_standard_py_prompt(source_content: str) -> str:
    """生成标准 Python 输入对应的提示词。"""
    return _TIANTONG_STANDARD_PY_PROMPT.format(
        source_content=source_content,
        common_rules=TIANTONG_COMMON_CODE_RULES,
        monitor_skeleton=_inject_time_converter_snippet(TIANTONG_MONITOR_SKELETON),
    )


TIANTONG_OPTIMIZATION_PROMPT = """
# 任务：天瞳代码向量化重构

将 `basic_code` 重写为高性能向量化代码，**在提升性能的同时，必须严格保证监控语义与原代码 100% 一致**。

## 基础代码
```python
{basic_code}
```

## 核心约束（违反即失败）
1.  **语义绝对保留**：
    - **预处理**：严禁修改采样频率、对齐基准及补点策略（尤其是 `next-value hold` 绝不可改为线性插值）。`main_compute` 开头已用 `convert_context_time_to_timestamp(context)` 把 `Time` 字符串统一转为时间戳；`preprocess_data` 只按数值时间戳运算。输入保护必须用 `_to_1d_float_array` 统一处理 `Time/Value`，避免对标量/0维数组调用 `len()`。
    - **业务逻辑**：阈值、比较符、状态机跳转、告警等级必须逐字复刻。
2.  **彻底向量化**：
    - 目标是消除所有 `for`/`while` 及推导式。
    - **豁免权**：仅当逻辑在数学上不可向量化时（如强依赖上一时刻状态的复杂递归）才允许保留循环。
3.  **循环强制注释**：
    - 所有保留的循环，**必须**在紧邻上一行添加 `# loop_reason: <具体原因>`。
    - 格式要求：**同缩进、无空行**。**无注释的循环视为违规**。
4.  **技术限制**：
    {hard_limits}

## 向量化实现指引
- **非线性对齐**：`numpy.searchsorted` + 索引映射（next-value hold），禁用 `numpy.interp`
- **条件分支**：布尔掩码 + 数组赋值、`numpy.select`，**禁用 `numpy.where`**（含违禁词"where"）
  示例：`result = numpy.full(n, default); result[mask] = value`
- **滑动窗口**：`numpy.lib.stride_tricks.as_strided` 或 `pandas.rolling`
- **状态时长**：`numpy.diff` + `numpy.nonzero` 找变化点，索引差值算时长
- **周期控制**：保留 `last_check_timestamp/last_check_index`，确保频率控制
- **连续判断**：调用 `check_continuous_duration`（基于时间轴），禁用简单计数器

## 关键代码模式
```python
import numpy as np

# 1) 单数组运算
values = numpy.array(context["SENSOR"]["Value"])
squared = values ** 2

# 2) 多数组加权融合
temp = numpy.array(context["TEMP"]["Value"])
humidity = numpy.array(context["HUMIDITY"]["Value"])
combined = temp * 0.7 + humidity * 0.3

# 3) 条件过滤/状态映射
pressure = numpy.array(context["PRESSURE"]["Value"])
high_pressure = pressure[pressure > 1000]
status = numpy.array(context["DEVICES"]["Value"])
status_map = {{"online": 1, "offline": 0, "error": -1}}
encoded_status = numpy.vectorize(status_map.get)(status, 0)

# 4) 滑动窗口/异常检测
window_size = 10
vals = numpy.array(context["MEAS"]["Value"])
stride = vals.strides[0]
window_view = numpy.lib.stride_tricks.as_strided(
    vals,
    shape=(len(vals) - window_size + 1, window_size),
    strides=(stride, stride),
)
means = numpy.mean(window_view, axis=1)
stds = numpy.std(window_view, axis=1)
anomaly_mask = numpy.abs(window_view - means[:, None]) > 2 * stds[:, None]

# 5) 状态段持续时间（注意：time_arr需要先转换为时间戳数组）
states = numpy.array(context["SYSTEM"]["Value"])
time_raw = context["SYSTEM"]["Time"]
time_arr = numpy.array([parse_time_to_timestamp(t) for t in time_raw], dtype=float)
change_pts = numpy.nonzero(states[1:] != states[:-1])[0] + 1
starts = numpy.concatenate(([0], change_pts))
ends = numpy.concatenate((change_pts, [len(states)]))
durations = time_arr[ends - 1] - time_arr[starts]
state_durations = numpy.stack([states[starts], durations], axis=1)

# 6) 每小时聚合（注意：时间戳需要先转换）
import pandas as pd
time_raw = context["DATA"]["Time"]
timestamps = numpy.array([parse_time_to_timestamp(t) for t in time_raw], dtype=float)
values = numpy.array(context["DATA"]["Value"])
hours = timestamps // 3600
hourly_avg = pd.Series(values).groupby(hours).mean().reset_index().values

# 7) 多序列统计（需要 pandas 时）
import pandas as pd  # 若基础代码允许
series_df = pd.DataFrame(context["MULTI_SERIES"]["Data"])
correlation_matrix = series_df.corr().values

# 8) 批量数据格式转换（注意：timestamp字段需要先转换）
import pandas as pd
raw_records = context['LEGACY']['Records']
df = pd.DataFrame(raw_records, columns=['id', 'name', 'value', 'timestamp'])
df['name'] = df['name'].str.strip().str.upper()
df['value'] = pd.to_numeric(df['value'])
df['timestamp'] = df['timestamp'].apply(lambda x: parse_time_to_timestamp(x) if isinstance(x, str) else x)
formatted_records = df.to_dict('records')
```

## 逻辑自检清单
- [ ] **完整性**：传感器、告警等级、状态机跳转是否与 `basic_code` 完全一致？
- [ ] **数值一致**：是否擅自添加了 `abs` 或修改了比较符（`>` vs `>=`）？
- [ ] **独立性**：不同链路的 Timer/Counter 是否做到了状态隔离？
- [ ] **循环合规**：所有保留的循环是否都标注了 `# loop_reason:`？

## 参考资料
{vector_requirements}
{vector_patterns}

## 逻辑一致性与自检
- **完整链路**：逐条比对 `basic_code` 的传感器、告警等级、状态机与跳转，确认没有缺失或新增未授权逻辑。
- **采样/对齐策略不变**：逐条核对 `preprocess_data` 的基准时间轴与补点/插值策略是否与 `basic_code` 完全一致；若 `basic_code` 为 1Hz→8Hz 等升采样且要求“中间时刻取下一有效采样点值（next-value hold/向未来对齐）”，则优化后必须仍然满足该规则（例如可用 `numpy.searchsorted` + 索引裁剪实现右侧最近点映射），不得改为 `numpy.interp`。
- **周期/频率**：确保所有“每 Ts 秒检查”依旧使用 `last_check_timestamp/last_check_index` 控制周期，包含“先决条件→刷新时间→未达周期直接返回→达到周期执行”的完整流程。
- **连续时长**：凡是“连续 T 秒”判断，必须调用或等价封装 `check_continuous_duration`，禁止用累计次数替代；若原脚本缺失需先补齐。
- **状态切换**：初始→持续→异常等阶段流转要按原顺序执行，异常链路不能吞掉持续链路，且每次转入新阶段都要刷新对应缓存或索引。
- **数值一致**：严禁擅自加入 `numpy.abs`、更改 `<`/`<=` 等比较符、调换差值方向，所有计算需与输入描述逐字对齐。
- **独立状态**：不同链路的 `Timer/Counter/last_check_timestamp` 不得复用；触发条件未满足时立即返回，不更新其它状态。

## 输出要求
1. 输出优化后的完整 Python 源码，注释必须正面描述代码逻辑，严禁出现"修复：XXX"、"避免使用XXX"、"替代XXX"等提及违禁词或说明修改历史的注释。
2. 默认禁止出现循环；若必须保留循环，必须逐个满足第 3 条 `# loop_reason:` 硬门槛。
3. 最终校验：传感器/告警/状态机/阈值/时间控制与 `basic_code` 完全一致。
"""


def build_tiantong_optimization_prompt(basic_code: str) -> str:
    """根据基础代码拼装带有所有硬性限制的优化提示。"""
    return TIANTONG_OPTIMIZATION_PROMPT.format(
        basic_code=basic_code,
        hard_limits=TIANTONG_HARD_LIMITS,
        vector_requirements=VECTOR_OPTIMIZATION_SECTION,
        vector_patterns=VECTOR_OPTIMIZATION_PATTERNS,
    )


# ============================================================================
# 代码修复提示词
# ============================================================================

_TIANTONG_FIX_PROMPT = """你是天瞳监控系统的代码修复专家。下方代码未通过天瞳规范测试，请根据错误信息修复代码。

【当前代码】
```python
{code}
```

【测试错误】
{error}

【天瞳硬性约束】
{hard_limits}

【修复要求】
1. 仅修复导致测试失败的问题，保持其他逻辑不变
2. 必须有 `main_compute(context)` 函数作为入口，且只有一个参数
3. **注意**：`main_compute`函数开头必须调用`context = convert_context_time_to_timestamp(context)`将所有Time列从字符串转换为浮点数时间戳
4. **数据输入保护**：若代码中有 `preprocess_data` 或类似数据预处理方法，应使用 `_to_1d_float_array` 工具函数统一处理Time/Value字段，所有数据验证由该工具函数处理，`main_compute` 无需任何前置检查
4.1 `convert_context_time_to_timestamp` 必须严格按骨架示例实现原样使用，禁止改写为基于 `pandas.to_datetime` 的实现，也不要通过 `len(Time)` 或 `Time[0]` 做类型分支判断。
5. 只能使用白名单内的第三方包：pandas, numpy, scipy, matplotlib, pywt, sklearn, torch, keras, tensorflow, openpyxl, xlrd, statistics, operator, itertools
6. 修复后的注释必须正面描述代码功能，严禁添加"修复：使用XX替代YY"、"避免使用XX"等提及违禁词或说明修复历史的注释
7. 输出完整的修复后代码

【输出】
直接输出修复后的完整 Python 代码（原有的代码间注释需要保留）。
"""

def build_tiantong_fix_prompt(code: str, error: str) -> str:
    """构建修复代码的提示词。"""
    return _TIANTONG_FIX_PROMPT.format(
        code=code,
        error=error,
        hard_limits=TIANTONG_HARD_LIMITS,
    )


# ============================================================================
# 特征提取相关
# ============================================================================

# LLM特征提取提示词

FEATURE_EXTRACTION_PROMPT = """
请分析以下特征工程代码，生成完整的 extract_features_from_context 函数。

原始特征工程代码：
```python
{actual_code}
```

你需要生成的函数必须以下面的代码开头（这部分是固定的，请保持原样）：
```python
def extract_features_from_context(context: dict[str, dict[str, typing.Union[str, float]]]):
    \"\"\"从context中提取特征\"\"\"
    # 将context转换为DataFrame
    data = {{}}
    min_len = float('inf')

    for key, value in context.items():
        if isinstance(value, dict) and "Value" in value and isinstance(value["Value"], list):
            data[key] = value["Value"]
            min_len = min(min_len, len(value["Value"]))
        elif isinstance(value, list):
            data[key] = value
            min_len = min(min_len, len(value))

    if min_len == float('inf') or min_len == 0:
        return None

    # 截断列表以匹配最短长度
    for key in data:
        data[key] = data[key][:min_len]

    try:
        df = pd.DataFrame(data)
```

要求：
1. 分析原始代码中的 import 语句，如果函数中使用了这些导入的模块/函数，必须在输出的函数代码之前包含对应的 import 语句（例如：原代码有 `from scipy import stats`，函数中使用了 `stats.zscore()`，则输出时需要在函数定义前加上 `import scipy.stats as stats`）
2. 保持上述函数开头完全不变
3. 在 df = pd.DataFrame(data) 之后，根据原始特征工程代码添加特征处理逻辑
4. 最后必须返回一个列表，包含按FEATURE_COLS顺序排列的特征值（注意：FEATURE_COLS是全局变量，不要在函数内部重新定义，只需使用即可！）
5. 只使用pandas、numpy、statistics等允许的库且不能使用max()、mean()、std()函数，必须使用numpy.nanmax()、numpy.nanmean()、numpy.nanstd()函数
6. 确保特征处理逻辑与原始代码一致
7. 函数必须以 except Exception: return None 结尾处理异常

请直接返回完整代码（包含必要的import语句和函数定义），不要包含其他说明：
"""

# 默认特征提取代码（片段形式，用于简单场景）
DEFAULT_FEATURE_EXTRACTION = "        return [df[col].iloc[-1] if col in df.columns else 0.0 for col in FEATURE_COLS]"

# 默认完整特征提取函数（用于LLM生成失败时的后备）
DEFAULT_EXTRACT_FEATURES_FUNCTION = '''
def extract_features_from_context(context: dict[str, dict[str, typing.Union[str, float]]]):
    """从context中提取特征"""
    # 将context转换为DataFrame
    data = {}
    min_len = float('inf')

    for key, value in context.items():
        if isinstance(value, dict) and "Value" in value and isinstance(value["Value"], list):
            data[key] = value["Value"]
            min_len = min(min_len, len(value["Value"]))
        elif isinstance(value, list):
            data[key] = value
            min_len = min(min_len, len(value))

    if min_len == float('inf') or min_len == 0:
        return None

    # 截断列表以匹配最短长度
    for key in data:
        data[key] = data[key][:min_len]

    try:
        df = pd.DataFrame(data)
        return [df[col].iloc[-1] if col in df.columns else 0.0 for col in FEATURE_COLS]
    except Exception:
        return None
'''

# 特征提取验证关键词
FEATURE_VALIDATION_KEYWORDS = ["df", "dataframe", "feature", "col"]

# ============================================================================
# 通用代码模板
# ============================================================================

# 基础代码头部
BASE_CODE_HEADER = '''#!/usr/bin/env python3
"""
功能：{alert_name}
检测目标：{detection_target}
生成时间：{current_date}
"""

import pandas as pd
import numpy as np
import statistics
import Event
import typing
'''

# 数学库导入（某些模型需要）
MATH_IMPORT = "import math"

# 安全转换函数
SAFE_CONVERT_FUNCTION = '''
def safe_convert(value):
    """安全数值转换"""
    if isinstance(value, (list, tuple)):
        return float(value[0]) if len(value) > 0 else 0.0
    return float(value)'''

# 特征提取函数框架
EXTRACT_FEATURES_FUNCTION = '''
def extract_features_from_context(context: dict[str, dict[str, typing.Union[str, float]]]):
    """从context中提取特征"""
    # 将context转换为DataFrame
    data = {{}}
    min_len = float('inf')

    for key, value in context.items():
        if isinstance(value, dict) and "Value" in value and isinstance(value["Value"], list):
            data[key] = value["Value"]
            min_len = min(min_len, len(value["Value"]))
        elif isinstance(value, list):
            data[key] = value
            min_len = min(min_len, len(value))

    if min_len == float('inf') or min_len == 0:
        return None

    # 截断列表以匹配最短长度
    for key in data:
        data[key] = data[key][:min_len]

    try:
        df = pd.DataFrame(data)

{feature_extraction_code}

    except Exception:
        return None'''

# 主计算函数框架
MAIN_COMPUTE_FUNCTION = '''
def main_compute(context: dict[str, dict[str, typing.Union[str, float]]]):
    """主计算函数 - 固定签名"""
    context = convert_context_time_to_timestamp(context)

    # 提取特征
    features = extract_features_from_context(context)
    features = np.nan_to_num(np.asarray(features)).tolist()

    # 预测
    {predict_call}

    # 判断是否需要告警
    {threshold_check}
        # 创建告警事件
        event = Event.Event()

        # 设置告警时间
        try:
            event_time_source = next((k for k in context if isinstance(context[k], dict) and "Time" in context[k] and context[k]["Time"]), None)
            event.time = context[event_time_source]["Time"][-1] if event_time_source else 0
        except (KeyError, IndexError, TypeError, StopIteration):
            event.time = 0

        # 设置告警等级和属性
        event.eventRank = ALERT_LEVEL
        event.attr = {{
            "alert_type": "{alert_name}",
            "description": {description_code},
            "threshold": THRESHOLD
        }}

        return event

    return None'''

# ============================================================================
# 随机森林模板
# ============================================================================

# 随机森林分类预测函数
RANDOM_FOREST_CLASSIFICATION_PREDICT = '''def predict_with_tree_params(sample, tree_data):
    """使用树参数对单个样本进行预测"""
    feature = tree_data["feature"]
    threshold = tree_data["threshold"]
    children_left = tree_data["children_left"]
    children_right = tree_data["children_right"]
    value = tree_data["value"]

    node_id = 0
    while children_left[node_id] != children_right[node_id]:
        if sample[feature[node_id]] <= threshold[node_id]:
            node_id = children_left[node_id]
        else:
            node_id = children_right[node_id]

    node_value = value[node_id][0]
    total = sum(node_value)
    proba = node_value[1] / total if total > 0 else 0.0
    return proba

def predict_anomaly_probability(features):
    """预测异常概率"""
    trees_data = FOREST_PARAMS["trees"]
    tree_probas = [predict_with_tree_params(features, tree_data) for tree_data in trees_data]
    avg_proba = sum(tree_probas) / len(FOREST_PARAMS["trees"]) if FOREST_PARAMS["trees"] else 0.0
    return avg_proba'''

# 随机森林回归预测函数
RANDOM_FOREST_REGRESSION_PREDICT = '''def predict_with_tree_params(sample, tree_data):
    """使用树参数对单个样本进行预测"""
    feature = tree_data["feature"]
    threshold = tree_data["threshold"]
    children_left = tree_data["children_left"]
    children_right = tree_data["children_right"]
    value = tree_data["value"]

    node_id = 0
    while children_left[node_id] != children_right[node_id]:
        if sample[feature[node_id]] <= threshold[node_id]:
            node_id = children_left[node_id]
        else:
            node_id = children_right[node_id]

    return value[node_id][0][0]

def predict_regression_value(features):
    """预测回归值"""
    trees_data = FOREST_PARAMS["trees"]
    tree_values = [predict_with_tree_params(features, tree_data) for tree_data in trees_data]
    avg_value = sum(tree_values) / len(FOREST_PARAMS["trees"]) if FOREST_PARAMS["trees"] else 0.0
    return avg_value'''

# 随机森林配置
RANDOM_FOREST_CONFIG = {
    "classification": {
        "predict_call": "probability = predict_anomaly_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"分类预测异常，概率为 {probability:.4f}"',
        "predict_function": RANDOM_FOREST_CLASSIFICATION_PREDICT,
    },
    "regression": {
        "predict_call": "predicted_value = predict_regression_value(features)",
        "threshold_check": "if predicted_value > THRESHOLD * 2 or predicted_value < THRESHOLD / 2:",
        "description_code": 'f"回归预测异常，预测值为 {predicted_value:.4f}"',
        "predict_function": RANDOM_FOREST_REGRESSION_PREDICT,
    },
}

# ============================================================================
# 孤立森林模板
# ============================================================================

ISOLATION_FOREST_PREDICT = '''def predict_with_tree_params(sample, tree_data):
    """使用孤立森林树参数对单个样本进行预测"""
    feature = tree_data["feature"]
    threshold = tree_data["threshold"]
    children_left = tree_data["children_left"]
    children_right = tree_data["children_right"]

    node_id = 0
    path_length = 0

    while children_left[node_id] != children_right[node_id]:
        if sample[feature[node_id]] <= threshold[node_id]:
            node_id = children_left[node_id]
        else:
            node_id = children_right[node_id]
        path_length += 1

    return path_length

def predict_anomaly_score(features):
    """预测异常分数"""
    trees_data = FOREST_PARAMS["trees"]
    path_lengths = [predict_with_tree_params(features, tree_data) for tree_data in trees_data]
    avg_path_length = sum(path_lengths) / len(path_lengths) if path_lengths else 0.0

    sample_size = FOREST_PARAMS.get("sample_size", 256)
    c_value = FOREST_PARAMS.get("c_value", 0.0)

    if c_value > 0:
        score = 2 ** (-avg_path_length / c_value)
    else:
        score = 0.0

    return score'''

ISOLATION_FOREST_CONFIG = {
    "predict_call": "anomaly_score = predict_anomaly_score(features)",
    "threshold_check": "if anomaly_score >= THRESHOLD:",
    "description_code": 'f"孤立森林检测异常，异常分数为 {anomaly_score:.4f}"',
    "predict_function": ISOLATION_FOREST_PREDICT,
}

# ============================================================================
# 逻辑回归模板
# ============================================================================

# 逻辑回归二分类预测函数模板
LOGISTIC_REGRESSION_BINARY_PREDICT = '''def sigmoid(x):
    """Sigmoid激活函数"""
    import math
    return 1 / (1 + math.exp(-min(max(x, -500), 500)))  # 防止溢出

def predict_probability(features):
    """预测异常概率"""
    # 计算线性组合
    linear_combination = MODEL_PARAMS["intercept"]
    for i, feature_value in enumerate(features):
        if i < len(MODEL_PARAMS["coef"]):
            linear_combination += MODEL_PARAMS["coef"][i] * feature_value

    # 应用sigmoid函数
    probability = sigmoid(linear_combination)
    return probability'''

# 逻辑回归多分类预测函数模板
LOGISTIC_REGRESSION_MULTICLASS_PREDICT = '''def softmax(scores):
    """Softmax函数"""
    import math
    # 防止数值溢出
    max_score = max(scores)
    exp_scores = [math.exp(score - max_score) for score in scores]
    sum_exp = sum(exp_scores)
    return [exp_score / sum_exp for exp_score in exp_scores]

def predict_probability(features):
    """预测各类别概率"""
    scores = []

    # 计算每个类别的得分
    for class_coef, class_intercept in zip(MODEL_PARAMS["coef"], MODEL_PARAMS["intercept"]):
        score = class_intercept
        for i, feature_value in enumerate(features):
            if i < len(class_coef):
                score += class_coef[i] * feature_value
        scores.append(score)

    # 应用softmax
    probabilities = softmax(scores)

    # 返回异常类别的概率（假设最后一个类别为异常）
    return probabilities[-1] if len(probabilities) > 1 else probabilities[0]'''

LOGISTIC_REGRESSION_CONFIG = {
    "binary_classification": {
        "predict_call": "probability = predict_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"逻辑回归预测异常，概率为 {probability:.4f}"',
        "predict_function": LOGISTIC_REGRESSION_BINARY_PREDICT,
    },
    "multiclass_classification": {
        "predict_call": "probability = predict_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"逻辑回归预测异常，概率为 {probability:.4f}"',
        "predict_function": LOGISTIC_REGRESSION_MULTICLASS_PREDICT,
    },
}

# ============================================================================
# Gradient Boosting模板
# ============================================================================

# Gradient Boosting分类预测函数模板
GRADIENT_BOOST_CLASSIFICATION_PREDICT = '''def predict_tree(features, tree_dict):
    """使用单棵树进行预测"""
    def traverse_node(node_idx):
        # 获取节点信息
        feature_idx = tree_dict["feature"][node_idx]
        threshold = tree_dict["threshold"][node_idx]
        left_child = tree_dict["children_left"][node_idx]
        right_child = tree_dict["children_right"][node_idx]

        # 如果是叶子节点，返回叶子值
        if left_child == right_child:  # 叶子节点
            return tree_dict["value"][node_idx][0][0]

        # 检查特征索引是否有效
        if feature_idx >= len(features) or feature_idx < 0:
            # 特征索引无效，默认走左子树
            return traverse_node(left_child)

        # 根据特征值决定走向
        if features[feature_idx] <= threshold:
            return traverse_node(left_child)
        else:
            return traverse_node(right_child)

    return traverse_node(0)

def predict_probability(features):
    """预测异常概率"""
    trees = MODEL_PARAMS["trees"]
    learning_rate = MODEL_PARAMS.get("learning_rate", 0.1)

    # 初始预测值
    prediction = 0.0

    # 累加所有树的预测
    for tree_dict in trees:
        tree_prediction = predict_tree(features, tree_dict)
        prediction += learning_rate * tree_prediction

    # 应用sigmoid函数转换为概率
    import math
    probability = 1 / (1 + math.exp(-min(max(prediction, -500), 500)))
    return probability'''

# Gradient Boosting回归预测函数模板
GRADIENT_BOOST_REGRESSION_PREDICT = '''def predict_tree(features, tree_dict):
    """使用单棵树进行预测"""
    def traverse_node(node_idx):
        # 获取节点信息
        feature_idx = tree_dict["feature"][node_idx]
        threshold = tree_dict["threshold"][node_idx]
        left_child = tree_dict["children_left"][node_idx]
        right_child = tree_dict["children_right"][node_idx]

        # 如果是叶子节点，返回叶子值
        if left_child == right_child:  # 叶子节点
            return tree_dict["value"][node_idx][0][0]

        # 检查特征索引是否有效
        if feature_idx >= len(features) or feature_idx < 0:
            # 特征索引无效，默认走左子树
            return traverse_node(left_child)

        # 根据特征值决定走向
        if features[feature_idx] <= threshold:
            return traverse_node(left_child)
        else:
            return traverse_node(right_child)

    return traverse_node(0)

def predict_regression_value(features):
    """预测回归值"""
    trees = MODEL_PARAMS["trees"]
    learning_rate = MODEL_PARAMS.get("learning_rate", 0.1)

    # 初始预测值
    prediction = 0.0

    # 累加所有树的预测
    for tree_dict in trees:
        tree_prediction = predict_tree(features, tree_dict)
        prediction += learning_rate * tree_prediction

    return prediction'''

GRADIENT_BOOST_CONFIG = {
    "classification": {
        "predict_call": "probability = predict_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"梯度提升分类预测异常，概率为 {probability:.4f}"',
        "predict_function": GRADIENT_BOOST_CLASSIFICATION_PREDICT,
    },
    "regression": {
        "predict_call": "predicted_value = predict_regression_value(features)",
        "threshold_check": "if abs(predicted_value) > THRESHOLD:",
        "description_code": 'f"梯度提升回归预测异常，预测值为 {predicted_value:.4f}"',
        "predict_function": GRADIENT_BOOST_REGRESSION_PREDICT,
    },
}

# ============================================================================
# AdaBoost模板
# ============================================================================

# AdaBoost分类预测函数模板
ADABOOST_CLASSIFICATION_PREDICT = '''def predict_tree(features, tree_dict):
    """使用单棵树进行预测"""
    def traverse_node(node_idx):
        # 获取节点信息
        feature_idx = tree_dict["feature"][node_idx]
        threshold = tree_dict["threshold"][node_idx]
        left_child = tree_dict["children_left"][node_idx]
        right_child = tree_dict["children_right"][node_idx]

        # 如果是叶子节点，返回叶子值
        if left_child == right_child:  # 叶子节点
            return tree_dict["value"][node_idx][0][0]

        # 检查特征索引是否有效
        if feature_idx >= len(features) or feature_idx < 0:
            # 特征索引无效，默认走左子树
            return traverse_node(left_child)

        # 根据特征值决定走向
        if features[feature_idx] <= threshold:
            return traverse_node(left_child)
        else:
            return traverse_node(right_child)

    return traverse_node(0)

def predict_probability(features):
    """预测异常概率"""
    estimators = MODEL_PARAMS["estimators"]
    estimator_weights = MODEL_PARAMS.get("estimator_weights", [])

    # 如果没有权重，使用均等权重
    if not estimator_weights:
        estimator_weights = [1.0] * len(estimators)

    # 累加所有弱学习器的加权预测
    weighted_sum = 0.0
    total_weight = 0.0

    for i, tree_dict in enumerate(estimators):
        if i < len(estimator_weights):
            weight = estimator_weights[i]
            tree_prediction = predict_tree(features, tree_dict)
            weighted_sum += weight * tree_prediction
            total_weight += weight

    # 计算加权平均
    if total_weight > 0:
        prediction = weighted_sum / total_weight
    else:
        prediction = 0.0

    # 应用sigmoid函数转换为概率
    import math
    probability = 1 / (1 + math.exp(-min(max(prediction, -500), 500)))
    return probability'''

# AdaBoost回归预测函数模板
ADABOOST_REGRESSION_PREDICT = '''def predict_tree(features, tree_dict):
    """使用单棵树进行预测"""
    def traverse_node(node_idx):
        # 获取节点信息
        feature_idx = tree_dict["feature"][node_idx]
        threshold = tree_dict["threshold"][node_idx]
        left_child = tree_dict["children_left"][node_idx]
        right_child = tree_dict["children_right"][node_idx]

        # 如果是叶子节点，返回叶子值
        if left_child == right_child:  # 叶子节点
            return tree_dict["value"][node_idx][0][0]

        # 检查特征索引是否有效
        if feature_idx >= len(features) or feature_idx < 0:
            # 特征索引无效，默认走左子树
            return traverse_node(left_child)

        # 根据特征值决定走向
        if features[feature_idx] <= threshold:
            return traverse_node(left_child)
        else:
            return traverse_node(right_child)

    return traverse_node(0)

def predict_regression_value(features):
    """预测回归值"""
    estimators = MODEL_PARAMS["estimators"]
    estimator_weights = MODEL_PARAMS.get("estimator_weights", [])

    # 如果没有权重，使用均等权重
    if not estimator_weights:
        estimator_weights = [1.0] * len(estimators)

    # 累加所有弱学习器的加权预测
    weighted_sum = 0.0
    total_weight = 0.0

    for i, tree_dict in enumerate(estimators):
        if i < len(estimator_weights):
            weight = estimator_weights[i]
            tree_prediction = predict_tree(features, tree_dict)
            weighted_sum += weight * tree_prediction
            total_weight += weight

    # 计算加权平均
    if total_weight > 0:
        prediction = weighted_sum / total_weight
    else:
        prediction = 0.0

    return prediction'''

ADABOOST_CONFIG = {
    "classification": {
        "predict_call": "probability = predict_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"AdaBoost分类预测异常，概率为 {probability:.4f}"',
        "predict_function": ADABOOST_CLASSIFICATION_PREDICT,
    },
    "regression": {
        "predict_call": "predicted_value = predict_regression_value(features)",
        "threshold_check": "if abs(predicted_value) > THRESHOLD:",
        "description_code": 'f"AdaBoost回归预测异常，预测值为 {predicted_value:.4f}"',
        "predict_function": ADABOOST_REGRESSION_PREDICT,
    },
}

# ============================================================================
# SVM模板
# ============================================================================

# SVM分类预测函数模板
SVM_CLASSIFICATION_PREDICT = '''def predict_probability(features):
    """预测异常概率"""
    # 获取SVM模型参数
    support_vectors = MODEL_PARAMS["support_vectors"]
    dual_coef = MODEL_PARAMS["dual_coef"]
    intercept = MODEL_PARAMS["intercept"]
    gamma = MODEL_PARAMS.get("gamma", "scale")
    kernel = MODEL_PARAMS.get("kernel", "rbf")

    # 计算决策函数值
    decision_value = intercept

    for i, support_vector in enumerate(support_vectors):
        # 计算核函数值
        if kernel == "linear":
            kernel_value = sum(features[j] * support_vector[j] for j in range(len(features)))
        elif kernel == "rbf":
            # RBF核函数
            if gamma == "scale":
                gamma_value = 1.0 / len(features)
            elif gamma == "auto":
                gamma_value = 1.0 / len(features)
            else:
                gamma_value = float(gamma)

            squared_distance = sum((features[j] - support_vector[j]) ** 2 for j in range(len(features)))
            import math
            kernel_value = math.exp(-gamma_value * squared_distance)
        elif kernel == "poly":
            # 多项式核函数
            degree = MODEL_PARAMS.get("degree", 3)
            coef0 = MODEL_PARAMS.get("coef0", 0.0)
            dot_product = sum(features[j] * support_vector[j] for j in range(len(features)))
            kernel_value = (gamma_value * dot_product + coef0) ** degree
        else:
            # 默认使用线性核
            kernel_value = sum(features[j] * support_vector[j] for j in range(len(features)))

        # 累加支持向量的贡献
        if i < len(dual_coef):
            decision_value += dual_coef[i] * kernel_value

    # 对于二分类，使用sigmoid函数转换为概率
    import math
    probability = 1 / (1 + math.exp(-min(max(decision_value, -500), 500)))
    return probability'''

# SVM回归预测函数模板
SVM_REGRESSION_PREDICT = '''def predict_regression_value(features):
    """预测回归值"""
    # 获取SVM模型参数
    support_vectors = MODEL_PARAMS["support_vectors"]
    dual_coef = MODEL_PARAMS["dual_coef"]
    intercept = MODEL_PARAMS["intercept"]
    gamma = MODEL_PARAMS.get("gamma", "scale")
    kernel = MODEL_PARAMS.get("kernel", "rbf")

    # 计算决策函数值
    decision_value = intercept

    for i, support_vector in enumerate(support_vectors):
        # 计算核函数值
        if kernel == "linear":
            kernel_value = sum(features[j] * support_vector[j] for j in range(len(features)))
        elif kernel == "rbf":
            # RBF核函数
            if gamma == "scale":
                gamma_value = 1.0 / len(features)
            elif gamma == "auto":
                gamma_value = 1.0 / len(features)
            else:
                gamma_value = float(gamma)

            squared_distance = sum((features[j] - support_vector[j]) ** 2 for j in range(len(features)))
            import math
            kernel_value = math.exp(-gamma_value * squared_distance)
        elif kernel == "poly":
            # 多项式核函数
            degree = MODEL_PARAMS.get("degree", 3)
            coef0 = MODEL_PARAMS.get("coef0", 0.0)
            dot_product = sum(features[j] * support_vector[j] for j in range(len(features)))
            kernel_value = (gamma_value * dot_product + coef0) ** degree
        else:
            # 默认使用线性核
            kernel_value = sum(features[j] * support_vector[j] for j in range(len(features)))

        # 累加支持向量的贡献
        if i < len(dual_coef):
            decision_value += dual_coef[i] * kernel_value

    return decision_value'''

SVM_CONFIG = {
    "classification": {
        "predict_call": "probability = predict_probability(features)",
        "threshold_check": "if probability >= THRESHOLD:",
        "description_code": 'f"SVM分类预测异常，概率为 {probability:.4f}"',
        "predict_function": SVM_CLASSIFICATION_PREDICT,
    },
    "regression": {
        "predict_call": "predicted_value = predict_regression_value(features)",
        "threshold_check": "if abs(predicted_value) > THRESHOLD:",
        "description_code": 'f"SVM回归预测异常，预测值为 {predicted_value:.4f}"',
        "predict_function": SVM_REGRESSION_PREDICT,
    },
}

# ============================================================================
# 通用LLM转换提示词
# ============================================================================

GENERAL_CONVERSION_PROMPT = """将以下代码转换为天瞳规范的告警检测代码：

原始代码：
{original_code}
```

## 转换要求

### 1. 函数签名（固定格式）
def main_compute(context: dict[str, dict[str, Union[str, float]]]):
    \"\"\"主计算函数\"\"\"
    # context格式: {{"参数名": {{"Value": [数值列表], "Time": [时间字符串列表，如"2025-12-30 04:29:35"]}}}}
    context = convert_context_time_to_timestamp(context)    
    # 检测逻辑...
    # 注意：若有数据预处理，应使用_to_1d_float_array工具函数处理Time/Value字段
    # 所有数据验证由_to_1d_float_array统一处理，无需手动检查
    return Event对象 或 None
```

### 2. 导入要求
- 必须导入：`import Event`
- 可选导入：`pandas`, `numpy`, `statistics`, `math`
- 禁止导入：其他第三方库

### 3. Event对象格式
```python
event = Event.Event()
event.time = 时间戳
event.eventRank = "告警等级"  # 如 "CL1", "CL2", "CL3"
event.attr = {{
    "alert_type": "告警类型",
    "description": "告警描述",
    "threshold": 阈值
}}
```

### 4. 事件记录（recording_alarm_map）
- 必须用 `recording_alarm_map` 记录预警信息，key 为传感器名称，value 结构必须包含：
  - `event_rank`：如 "CL1"/"CL2"
  - `event_desc`：告警描述
  - `event_conds`：触发条件文本
  - `event_time`：首次满足条件的时间戳
- 告警优先级：CL2 > CL1；同一传感器只保留最高等级告警，并在最终返回的 `Event.Event()` 中仅输出全局最高等级告警信息（或按需求组合输出，但不得出现同一传感器多等级并存）。

请生成完整的天瞳规范代码："""

