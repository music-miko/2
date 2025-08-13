# Mafia Bot — Final Build (2025 rules)

This bot implements your requested features:

- Mafia **auto-win** if **< 3 players alive** and **≥ 1 Mafia alive**.
- **Tag lines** for every special role when they use their **Night** power, posted in the **group**.
- **Two-step lynch**: Day voting selects a top candidate → then a **45s inline 👍/👎 poll**. 
  If 👍 > 👎 the target is **lynched**; else **no lynch**.
- **No mid-game GIFs** (Kill, Lynch, Win). Only text is posted mid-game. 
  The **final victory banner** may include **one optional GIF** (configurable with `FINAL_WIN_GIF`).
- **Last words**:
  - If Mafia target is **saved** by Doctor/Protection, **do not** request/forward last words.
  - If a player **dies**, they have **60 seconds** to DM the bot a message.
    The bot **forwards that message to the group** as a **separate post** (not merged with Night/Day logs).
- **Mafia targeting logic**:
  - Only **one kill** per Night from Mafia side. If multiple Mafia/Dons pick targets:
    - If a **Don** is alive, **Don's target wins**.
    - If there is **no living Don**, the **last Mafioso target** is used.
  - Mafia partners are **revealed to each other in PM** at the start of the game.
- After the game finishes, the bot asks the chat whether they'd like notifications when a new game starts in this chat with two inline buttons: **Yes🛎 / No ❌**.
- **Leaderboard & Seasons**:
  - Seasons count **from 2025**.
  - Tracks **wins**, **Rubies** (💎), **Levels** (Level = floor(xp/100)+1).
  - **+10 XP** for playing, **+20 XP** bonus for **winners**.
  - On **level up**, the user gets **+10💎** and a PM notification.
  - When a **new season** starts (year rollover), the bot will **announce** it in active chats and show **last season’s top 5**.

---

## 1) Quick Start

```bash
python -m venv .venv
. .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env to set BOT_TOKEN and BOT_USERNAME
python bot.py
```

Invite the bot to a **group** and make it **admin** (to see all messages). Commands:

- `/startgame` – open registration
- `/join` – join the current game (during registration)
- `/begin` – assign roles and start Night 1
- `/status` – show alive list and factions count
- `/cancel` – cancel the game

**Night (in PM):**
- Don/Mafioso: `/target <@user|id>`
- Doctor: `/save <@user|id>`
- Detective: `/check <@user|id>` (sends role privately) or `/shoot <@user|id>`

**Day (in group):**
- `/vote <@user|id>` to nominate someone
  - After 45s, the top nominee goes to a **👍/👎 poll** (45s). If 👍 > 👎 → lynch.

---

## 2) Configuration

- **No mid-game GIFs** are ever posted.
- The **final victory** post may include a **single GIF** if you set `FINAL_WIN_GIF` in `.env`.
- All data is stored locally in the `data/` folder as JSON (users, seasons, chats, games).

---

## 3) Season & Leveling

- Current season label is the year (e.g., `2025`). When the year changes, a new season starts.
- Each **completed game** gives every participant **+10 XP**. Winners get **+20 XP** bonus (total 30).
- **Level up** when crossing each 100 XP threshold; on level up: **+10💎** and a PM.
- Leaderboard: `/leaderboard` (global) or `/leaderboard_here` (this chat).

---

## 4) Admin & Safety

- **Owner-only** command: `/broadcast <text>` – sends to chats that opted in for notifications.
- Graceful error handling: the bot should keep running even if a message fails to send.

---

## 5) Notes

- This is a compact, readable implementation focused on your requested rules.
- You can extend roles and logic in `roles.py` and `engine.py` if needed.
- If you want MongoDB or Postgres later, swap out `storage.py`.

_Build generated on 2025-08-13._
