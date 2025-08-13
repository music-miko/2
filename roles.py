from dataclasses import dataclass, field
from typing import Optional, Dict, Set, List

MAFIA = {"Don", "Mafioso", "Consigliere", "Janitor", "Framer"}
TOWN  = {"Doctor", "Detective", "Bodyguard", "Mayor", "Commoner"}
NEUTRAL = {"SerialKiller", "Jester", "Amnesiac"}
ALL_ROLES = list(MAFIA | TOWN | NEUTRAL)

ROLE_INFO = {
    "Don": "Mafia leader. Chooses Night target.",
    "Mafioso": "Mafia soldier. Chooses Night target if Don is dead.",
    "Doctor": "Prevents one Night death on their target.",
    "Detective": "Check role at Night or attempt a shoot.",
    "Commoner": "No power; vote smart.",
}

TAGLINES = {
    "Don": "🕶️ The Don moves in the shadows…",
    "Mafioso": "🔪 A Mafioso prowls for blood…",
    "Doctor": "🩺 A Doctor prepares a life-saving kit.",
    "Detective": "🕵️ The Detective studies the night’s clues…",
}

def is_mafia(role: Optional[str]) -> bool:
    return role in MAFIA

def is_town(role: Optional[str]) -> bool:
    return role in TOWN

def is_neutral(role: Optional[str]) -> bool:
    return role in NEUTRAL
