"""独立安装的只读适配器；不导入对端，也不缓存实例。"""
import asyncio
import math


def verified(manager, pid):
    if not isinstance(pid, str) or not pid or pid.strip() != pid:
        return False
    rows = [p for p in manager.personas_v3 if p['name'] == pid]
    return len(rows) == 1 and manager.get_persona_v3_by_id(pid) == rows[0]


def active(context, name):
    matches = [m.star_cls for m in context.get_all_stars()
               if getattr(m, 'name', None) == name and getattr(m, 'activated', None) is True]
    if len(matches) == 1 and not isinstance(matches[0], type):
        return matches[0]


async def read_fish(context, pid):
    try:
        name = 'astrbot_plugin_fish_heart'
        inst = active(context, name)
        if inst is None or not verified(context.persona_manager, pid):
            return {}
        data = await asyncio.wait_for(asyncio.to_thread(inst.life_mood_v1, pid), .5)
        if (active(context, name) is not inst or not verified(context.persona_manager, pid)
                or not isinstance(data, dict) or type(data.get('v')) is not int or data['v'] != 1
                or data.get('persona') != pid or data.get('known') is not True
                or data.get('enabled') is not True):
            return {}
        result = {k: data[k] for k in ('in_nap', 'tired') if type(data.get(k)) is bool}
        drives = data.get('drives')
        if isinstance(drives, dict):
            values = {k: v for k, v in drives.items() if k in (
                'attachment','curiosity','intimacy','social','stress','fatigue','joy','reflection','duty')
                and type(v) in (int, float) and math.isfinite(v)}
            if values:
                result['drives'] = values
        return result
    except Exception:
        return {}


async def diary_link(plugin):
    manager = plugin.context.persona_manager
    pid = (await manager.get_default_persona_v3()).get('name')
    inst = active(plugin.context, 'astrbot_plugin_life')
    status = inst.life_diary_status_v1() if inst is not None else {}
    if not isinstance(status, dict) or type(status.get('v')) is not int or status['v'] != 1:
        return None, None, {}
    return inst, pid if verified(manager, pid) else None, status
