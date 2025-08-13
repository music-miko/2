import random, time
from dataclasses import dataclass, field
from typing import Dict, Optional, List, Set, Tuple
from roles import is_mafia, is_town, is_neutral, MAFIA, TOWN, NEUTRAL, TAGLINES

@dataclass
class Player:
    user_id: int
    name: str
    role: Optional[str] = None
    alive: bool = True

@dataclass
class Game:
    chat_id: int
    host_id: int
    phase: str = 'registration'  # registration -> night -> day -> ended
    players: Dict[int, Player] = field(default_factory=dict)
    # Night actions
    don_target: Optional[int] = None
    mafia_targets: List[int] = field(default_factory=list)  # last Mafioso target if no Don
    doctor_target: Optional[int] = None
    detective_action: Optional[Tuple[str,int]] = None  # ('check'|'shoot', uid)
    # For UX
    day_votes: Dict[int,int] = field(default_factory=dict)  # voter -> target
    lynch_candidate: Optional[int] = None
    lynch_yes: Set[int] = field(default_factory=set)
    lynch_no: Set[int] = field(default_factory=set)
    last_words_deadline: Dict[int, float] = field(default_factory=dict)  # uid -> epoch deadline
    saved_last_words: Dict[int, str] = field(default_factory=dict)       # text to post later

def alive_list(g: Game) -> List[Player]:
    return [p for p in g.players.values() if p.alive]

def counts(g: Game):
    town = sum(1 for p in alive_list(g) if is_town(p.role))
    mafia = sum(1 for p in alive_list(g) if is_mafia(p.role))
    neutral = sum(1 for p in alive_list(g) if is_neutral(p.role))
    return town, mafia, neutral

def should_mafia_auto_win(g: Game) -> bool:
    # Custom rule: if < 3 alive and at least 1 mafia alive -> Mafia win immediately
    alive_cnt = len(alive_list(g))
    if alive_cnt < 3:
        if any(is_mafia(p.role) for p in alive_list(g)):
            return True
    return False

def general_win_check(g: Game) -> Optional[str]:
    # Returns 'Mafia' | 'Town' | 'Neutral' | None
    if should_mafia_auto_win(g):
        return 'Mafia'
    t, m, n = counts(g)
    if m <= 0 and t > 0:
        return 'Town'
    if t <= 0 and m > 0:
        return 'Mafia'
    # SK-only end could be added here
    return None

def assign_roles_random(g: Game):
    ids = list(g.players.keys())
    random.shuffle(ids)
    n = len(ids)
    # minimal pack: Don, Mafioso, Doctor, Detective, Commoner...
    base = []
    if n >= 4:
        base = ['Don','Mafioso','Doctor','Detective'] + ['Commoner']*(n-4)
    elif n == 3:
        base = ['Don','Doctor','Commoner']
    else:
        base = ['Commoner']*n
    random.shuffle(base)
    for uid, role in zip(ids, base):
        g.players[uid].role = role

def night_tagline(role: Optional[str]) -> Optional[str]:
    return TAGLINES.get(role) if role else None

def apply_night(g: Game) -> Dict[str, Optional[int]]:
    """Resolve night into a dict of outcomes:
    return { 'killed': uid or None, 'saved': uid or None }
    """
    killed = None
    saved = None
    # choose mafia kill target
    if g.don_target is not None:
        killed = g.don_target
    elif g.mafia_targets:
        killed = g.mafia_targets[-1]
    # detective shoot
    if g.detective_action and g.detective_action[0] == 'shoot':
        # if detective shoots the same target, it confirms kill
        shot = g.detective_action[1]
        if killed is None:
            killed = shot
        else:
            # If both target different players, resolve both, but cap to one death: prefer mafia logic
            pass
    # doctor save overrides if matches
    if g.doctor_target is not None and killed == g.doctor_target:
        saved = killed
        killed = None
    return {'killed': killed, 'saved': saved}
