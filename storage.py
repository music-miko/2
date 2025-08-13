import json, os, time, threading
from typing import Dict, Any, Optional, List

DATA_DIR = os.path.join(os.path.dirname(__file__), 'data')
os.makedirs(DATA_DIR, exist_ok=True)

FILES = {
    'users': os.path.join(DATA_DIR, 'users.json'),
    'chats': os.path.join(DATA_DIR, 'chats.json'),
    'seasons': os.path.join(DATA_DIR, 'seasons.json'),
    'subs': os.path.join(DATA_DIR, 'subs.json'),
}

_locks = {k: threading.Lock() for k in FILES}

def _load(path: str) -> Any:
    if not os.path.exists(path):
        return {} if path.endswith('.json') else None
    with open(path, 'r', encoding='utf-8') as f:
        try:
            return json.load(f)
        except Exception:
            return {}

def _save(path: str, data: Any):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

def get_json(name: str) -> Dict:
    path = FILES[name]
    with _locks[name]:
        return _load(path)

def set_json(name: str, data: Dict):
    path = FILES[name]
    with _locks[name]:
        _save(path, data)

# Users
def ensure_user(user_id: int, name: str):
    users = get_json('users')
    u = users.get(str(user_id)) or {'name': name, 'wins': 0, 'games': 0, 'xp': 0, 'level': 1, 'ruby': 0}
    if name and (not u.get('name')):
        u['name'] = name
    users[str(user_id)] = u
    set_json('users', users)

def add_xp_and_maybe_level(user_id: int, add_xp: int) -> Optional[int]:
    users = get_json('users')
    u = users.get(str(user_id))
    if not u: return None
    before = u['xp']
    u['xp'] += add_xp
    lvl_before = u['level']
    lvl_after = (u['xp'] // 100) + 1
    leveled = None
    if lvl_after > lvl_before:
        u['level'] = lvl_after
        u['ruby'] += 10  # reward
        leveled = lvl_after
    users[str(user_id)] = u
    set_json('users', users)
    return leveled

def add_win(user_id: int):
    users = get_json('users')
    u = users.get(str(user_id))
    if not u: return
    u['wins'] = u.get('wins', 0) + 1
    users[str(user_id)] = u
    set_json('users', users)

# Seasons
def season_label_now(year_only=True) -> str:
    import datetime as dt
    now = dt.datetime.utcnow()
    return str(now.year) if year_only else (f"{now.year}-H1" if now.month<=6 else f"{now.year}-H2")

def ensure_season(season: str):
    seasons = get_json('seasons')
    seasons.setdefault('current', season)
    seasons.setdefault('tables', {})
    seasons['tables'].setdefault(season, {})
    set_json('seasons', seasons)

def rollover_if_year_changed() -> Optional[str]:
    seasons = get_json('seasons')
    current = seasons.get('current')
    now_lbl = season_label_now(year_only=True)
    if not current:
        seasons['current'] = now_lbl
        seasons.setdefault('tables', {})[now_lbl] = {}
        set_json('seasons', seasons)
        return None
    if current != now_lbl:
        # new season started
        seasons['current'] = now_lbl
        seasons.setdefault('tables', {})[now_lbl] = {}
        set_json('seasons', seasons)
        return now_lbl
    return None

def add_season_win(user_id: int):
    seasons = get_json('seasons')
    cur = seasons.get('current') or season_label_now(True)
    seasons.setdefault('tables', {}).setdefault(cur, {})
    tab = seasons['tables'][cur]
    tab[str(user_id)] = tab.get(str(user_id), 0) + 1
    set_json('seasons', seasons)

def top5_for_season(label: str):
    seasons = get_json('seasons')
    tab = seasons.get('tables', {}).get(label, {})
    arr = [(int(uid), wins) for uid, wins in tab.items()]
    arr.sort(key=lambda x: (-x[1], x[0]))
    return arr[:5]

def get_current_season() -> str:
    seasons = get_json('seasons')
    cur = seasons.get('current')
    if not cur:
        cur = season_label_now(True)
        ensure_season(cur)
    return cur

# Chat subscriptions
def set_chat_notify(chat_id: int, enabled: bool):
    subs = get_json('subs')
    subs[str(chat_id)] = bool(enabled)
    set_json('subs', subs)

def chat_notify_enabled(chat_id: int) -> bool:
    subs = get_json('subs')
    return bool(subs.get(str(chat_id), False))

def list_sub_chats() -> List[int]:
    subs = get_json('subs')
    return [int(k) for k, v in subs.items() if v]
