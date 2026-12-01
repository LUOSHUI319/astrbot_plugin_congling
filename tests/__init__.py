"""单测包标记。

这里做一件看起来不该出现在 `__init__` 里的事：把数据目录切走。
理由是时机——`unittest discover` 会先导入本包，再导入各测试模块，
而「建 data/」正是那些模块 import `astrbot` 时发生的。挂在包入口上，
无论跑哪个测试文件、跑全量还是单个，都能在出错之前先把目录换掉。

具体做了什么见 `_env.py`：插件数据根目录和 cwd 一起指向系统临时目录。
不这么做的话，跑一次测试就会在插件目录里留下 `data/`——`cmd_config.json`、
`t2i_templates`，以及 `plugin_data/.../congling.db`（本机真实记忆）。
打包发出去等于把记忆一起发了。
"""

from __future__ import annotations

try:  # 单独运行某个测试脚本时可能没有包上下文，这时由脚本自己调用
    from ._env import isolate_data_dir

    isolate_data_dir()
except Exception:  # pragma: no cover - 隔离失败不该让测试收集阶段直接崩
    pass
