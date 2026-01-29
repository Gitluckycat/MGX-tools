#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Desc   : 基于流程图/流程描述内容，将其转化为天瞳的实际监控代码

from metagpt.llm import LLM
from metagpt.tools.tool_registry import register_tool

CONVERTER_PROMOT = """
Mermaid 流程内容
```
{mermaid_content}
```

天瞳流程监控生成任务要求如下
1. 流程逻辑：依据提供的 Mermaid 流程图，实现完整的采样数据实时监控逻辑，涵盖全部判断与条件分支。
2. 输入数据：
    - 输入参数为 `context`，类型为 `dict`，每个字段为对应参数的采样数据。
    - 每个参数的采样数据包含 `Value`（值列表）和 `Time`（时间戳列表）。
3. 告警事件数据：
    - 使用 `Event` 包记录预警信息。
    - 每个事件需包含以下信息：
        - 事件等级：CL1、CL2等。
        - 告警信息：记录在 `recording_alarm_map`，`key` 为 `"传感器名称"`，`value` 为对应的告警信息。如：
            {{
                "slat1inboard": {{
                    "event_rank": "CL2",
                    "event_desc": "slat1inboard sensor warning CL2",
                    "event_conds": "num1计数大于20",
                    "event_time": "最开始的事件时间",
                }},
            }}
        - 事件触发时间戳：记录首次满足条件的时间戳。
    - 警告顺序：CL2>CL1，每个传感器只给出级别最高的警告。

4. 逻辑要求：
    - 如需计时，根据对应采样数据的时间进行计时，计时器不要重置。
    - 计数器封装一个Counter类、计时器封装一个Timer类处理。
    - 事件触发条件需精确对应流程图逻辑，有告警事件先记录，然后统一返回告警事件。
    - 需要注意采样数据的频率，参数对齐需基于时间戳，确保一致性。
    - 收集每个传感器的最高级别告警，最后将收集的告警统一处理。
    - 关键逻辑节点需要详细注释，确保易于理解和维护。
    - 每条分支所使用的传感器数据必须一一对应，确保逻辑严密且数据匹配。
5. 脚本结构：
    - 采用类的形式封装监控脚本逻辑，实现完整、无遗漏的mermaid流程图逻辑，类、方法、逻辑都需要有明确的中文注释。
    - 不同分支判断需要抽离方法，保持代码规范、整洁和逻辑清晰，必要处添加逻辑中文注释说明。
6. 其他要求：
    - 实现时可以参考代码结构示例，但需完整实现每个节点流程和传感器逻辑。
    - 计时、计数条件判断需确保正确性和准确性。
    - 任何临界值的判断，需依据流程图中详细描述进行处理。

Python 监控脚本代码结构示例如下：
```
import Event
import typing
import enum


class Regioner:
    \"\"\"数据段记录器，用于顺序记录数据段内的最大最小值，提升获取效率\"\"\"

    def __init__(self):
        self.b_name = ""
        self.b_index = 0
        self.sensor_firminmax = {{}}
        self.sensor_minmax = {{}}
        self.sensor_range = {{}}
        self.init_sensor_minmax()

    def init_sensor_minmax(self):
        sensors = [f"LE{{i}}IN" for i in range(1, 9)] + [f"LE{{i}}OT" for i in range(1, 9)]
        for sensor in sensors:
            self.sensor_firminmax[sensor] = (100000000, -100000000)
            self.sensor_minmax[sensor] = (100000000, -100000000)  # min, max
            self.sensor_range[sensor] = [
                100000000000,
                -100000000,
            ]  # min_index, max_index

    def check(self, branch: str, gnd: int = 0, index: int = 0, context: dict = {{}}):
        \"\"\"
        记录不同分支下，对应的数据段内的最大最小值
        :param branch: 分支名
        :param gnd: 0 地面，1空中
        :param index: 数据点索引值
        :param context: 包含不同sensor名的数据上下文
        :return:
        \"\"\"
        b_gnd_name = f"{{branch}}_gnd{{gnd}}"
        if self.b_name != b_gnd_name:
            self.b_name = b_gnd_name
            self.b_index = index
            self.init_sensor_minmax()

        for sensor in self.sensor_minmax.keys():
            value = context[sensor]["Value"][index]
            min1, max1 = self.sensor_firminmax[sensor]
            min2, max2 = self.sensor_minmax[sensor]

            if value < min1:
                min2 = min1
                min1 = value
                self.sensor_range[sensor][0] = index
            elif min1 < value < min2:
                min2 = value

            if value > max1:
                max2 = max1
                max1 = value
                self.sensor_range[sensor][1] = index
            elif max1 > value > max2:
                max2 = value

            self.sensor_firminmax[sensor] = (min1, max1)
            sec_min = min2 if min2 != 100000000 else self.sensor_firminmax[sensor][0]
            sec_max = max2 if max2 != -100000000 else self.sensor_firminmax[sensor][1]
            self.sensor_minmax[sensor] = (sec_min, sec_max)

    def reset(self):
        self.b_name = ""
        self.init_sensor_minmax()

    def variation(self, sensor: str) -> float:
        min, max = self.sensor_minmax[sensor]
        if max == 0:
            return 0.0
        return (max - min) / max


class Counter:
    \"\"\"计数器类，记录计数和开始时间\"\"\"

    def __init__(self):
        self.count = 0
        self.start_index = None

    def increment(self, current_index: int):
        \"\"\"增加计数，如果是首次计数则记录起始索引
        Args:
            current_index: 当前数据索引
        \"\"\"
        if self.start_index is None:
            self.start_index = current_index
        self.count += 1

    def reset(self):
        \"\"\"重置计数器\"\"\"
        self.count = 0
        self.start_index = None


class Timer:
    \"\"\"独立计时器类\"\"\"

    def __init__(self, timeout: float = 60):
        \"\"\"初始化计时器
        Args:
            timeout: 超时时间（秒），默认60秒
        \"\"\"
        self.start_time = None
        self.timeout = timeout

    def start(self, time: float):
        \"\"\"启动计时器
        Args:
            time: 开始时间戳
        \"\"\"
        if self.start_time is None:
            self.start_time = time

    def check(self, current_time: float, timeout: float = 60) -> bool:
        \"\"\"根据时间戳检查计时是否结束
        Args:
            current_time: 当前时间戳
            timeout: 超时时间（秒），默认60秒
        Returns:
            bool: True表示计时结束，False表示计时中或未开始
        \"\"\"
        if self.start_time is None:
            return False

        timeout = timeout or self.timeout
        elapsed_time = current_time - self.start_time
        if elapsed_time >= timeout:
            return True
        return False

    def reset(self):
        \"\"\"重置计时器\"\"\"
        self.start_time = None


class NHMonitorSystem:
    \"\"\"监控主逻辑类\"\"\"

    def create_alarm_event(self) -> Event.Event:
        \"\"\"根据当前告警信息集合创建最终的告警事件
        Returns:
            Event.Event: 创建的告警事件。无告警则不返回
        \"\"\"
        if not self.recording_alarm_map:
            # 空数据返回None，不产生告警事件
            return

        attrs = {{}}
        # 示例：recording_alarm_map[sensor_name] = {{"event_rank": "CL1", "event_time": 0, ...}}
        best_idx, (best_sensor, best_info) = max(
            enumerate(self.recording_alarm_map.items()),
            key=lambda t: t[1][1]["event_rank"],
        )  # 最高等级的第一个告警
        for idx, (sensor, info) in enumerate(self.recording_alarm_map.items()):
            if idx == best_idx:
                continue
            attrs[f"{{sensor}}_{{idx}}"] = info
        attrs.update(
            total_exec_cost_time=time.time() - self.start_time,
            event_no=best_idx,
        )
        event = Event.Event()
        event.eventRank = best_info["event_rank"]
        event.time = best_info["event_time"]
        event.attr = attrs
        return event


def main_compute(context: dict[str, dict[str, list[float]]]) -> Event.Event:
    \"\"\"外部调用主接口函数，必须使用该函数名
    Args:
        context: 输入数据字典
    Returns:
        Event.Event: 告警事件
    \"\"\"
    pass
```

请确保：
1. 完整实现 流程图中的所有逻辑，不得省略任何代码，提供的案例仅供参考。但 main_compute 必须为独立函数作为入口，不能作为类函数。
2. 主逻辑仅负责启动计时器，检查逻辑应在外部完成，计时器不得重置。
3. 尽可能使用函数来封装重复的逻辑，避免过多的重复代码产生
4. 除了 python 基础包外，如需额外使用，只能使用 pandas, numpy, scipy, matplotlib, operator, itertools, pywt, statistics, openpyxl, tensorflow, xlrd, pytorch, keras, scikit-learn。
5. 只能通过 `import xx` 的方式引入包，不能使用 `from xx import xxx` 的方式。比如，只能 `import datetime \n print(datetime.datetime)\n` 。
6. 不额外mock测试数据用于验证 `main_compute` 函数的功能

请根据上述要求生成脚本，输出到 nh_monitor.py 文件中。
"""


@register_tool(include_functions=["run"])
class TiantongFlowDiagramConverter:
    """
    根据 Mermaid 流程图/流程内容，转化为天瞳的监控脚本。
    仅支持输入是 Mermaid 流程的场景。
    """

    llm: LLM = None

    def __init__(self, **data):
        super().__init__(**data)
        self.llm = LLM()

    async def run(self, mermaid_content: str) -> str:
        """
        Args:
            mermaid_content: mermaid 流程内容
        """
        prompt = CONVERTER_PROMOT.format(mermaid_content=mermaid_content)
        resp = await self.llm.aask(prompt)
        return resp
