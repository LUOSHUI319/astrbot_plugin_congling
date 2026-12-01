"""测试环境工具：把插件数据目录和 AstrBot 自己的 data 目录一起钉到临时目录。

为什么需要三件事：

1. `core/paths.py` 的 `data_dir()` 在拿不到 AstrBot 真数据目录时会退回
   插件目录下的 `data/`，于是跑一次冒烟测试，插件目录里就多一个
   `data/plugin_data/.../congling.db`——里面是本机真实记忆，打包发出去等于把记忆发了。

2. AstrBot 的 `data/`（`cmd_config.json`、`t2i_templates`、`temp/`）由
   `astrbot.core.utils.astrbot_path` 决定，默认是 **cwd**，但可以用 `ASTRBOT_ROOT`
   环境变量改。设它比 chdir 干净：不依赖「谁先 import」，也不用管相对路径。

3. `paths.data_dir()` 自己是缓存优先的，所以还要把缓存写死，
   免得别的代码先调过一次就已经定下了落点。

用法：
    from _env import isolate_data_dir
    isolate_data_dir()      # 在 import astrbot / 构造插件之前调用
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

_isolated: Path | None = None


def isolate_data_dir(name: str = "congling_test_") -> Path:
    """切到临时目录：AstrBot 根目录、cwd、插件数据根目录都指向它，返回该目录。

    重复调用不会再换目录——同一个进程里的多个测试要看到同一个库，
    各换各的根反而互相看不见。
    """
    global _isolated
    if _isolated is not None:
        return _isolated

    root = Path(tempfile.mkdtemp(prefix=name))

    # 1) AstrBot 的 data / plugin_data / t2i_templates / temp（读环境变量，不缓存）
    os.environ["ASTRBOT_ROOT"] = str(root)

    # 2) 万一哪条路径没走 AstrBot 那套，cwd 也换过去
    os.chdir(root)

    # 3) 插件数据根目录（paths.data_dir() 是缓存优先，写进去就生效）
    from astrbot_plugin_congling.core import paths

    if paths._cache.get("root") is None:
        paths._cache["root"] = root

    _isolated = root
    return root
