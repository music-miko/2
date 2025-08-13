import os, asyncio, html, time
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode, ChatType
from telegram.ext import (
    ApplicationBuilder, CommandHandler, MessageHandler, CallbackQueryHandler,
    ContextTypes, filters, AIORateLimiter
)
from roles import ROLE_INFO, TAGLINES, is_mafia, is_town
from engine import Game, Player, alive_list, counts, general_win_check, assign_roles_random, night_tagline, apply_night
import storage

load_dotenv()
BOT_TOKEN = os.getenv('BOT_TOKEN')
BOT_USERNAME = os.getenv('BOT_USERNAME','').lstrip('@')
OWNER_ID = int(os.getenv('OWNER_ID','0') or 0)
FINAL_WIN_GIF = os.getenv('FINAL_WIN_GIF','')

if not BOT_TOKEN:
    raise SystemExit('BOT_TOKEN missing in .env')

GAMES = {}  # chat_id -> Game
VOTE_SECONDS = 45
POLL_SECONDS = 45
LAST_WORDS_SECONDS = 60

# ---------- Helpers ----------
def esc(x): return html.escape(str(x))

async def send_group(ctx: ContextTypes.DEFAULT_TYPE, chat_id: int, text: str):
    try:
        await ctx.bot.send_message(chat_id, text, parse_mode=ParseMode.HTML)
    except Exception:
        pass

async def send_pm(ctx: ContextTypes.DEFAULT_TYPE, user_id: int, text: str):
    try:
        await ctx.bot.send_message(user_id, text, parse_mode=ParseMode.HTML)
    except Exception:
        pass

def get_game(chat_id: int) -> Game | None:
    return GAMES.get(chat_id)

def ensure_game(chat_id: int, host_id: int) -> Game:
    g = GAMES.get(chat_id)
    if not g:
        g = Game(chat_id=chat_id, host_id=host_id)
        GAMES[chat_id] = g
    return g

def fmt_alive(g: Game) -> str:
    rows = []
    for p in alive_list(g):
        rows.append(f"• {esc(p.name)} ({esc(p.role or '?')})" if g.phase=='ended' else f"• {esc(p.name)}")
    t,m,n = counts(g)
    return "\n".join(rows) + f"\n\n<b>By faction:</b> Town {t} • Mafia {m} • Neutral {n}"

# ---------- Commands ----------
async def startgame(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return await update.message.reply_text('Run /startgame inside a group.')
    g = ensure_game(update.effective_chat.id, update.effective_user.id)
    g.phase = 'registration'
    g.players.clear()
    g.day_votes.clear()
    await send_group(ctx, g.chat_id, '🟢 <b>Registration open!</b> Type /join to join the game.')

async def join(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if not get_game(chat_id) or get_game(chat_id).phase!='registration':
        return
    g = get_game(chat_id)
    uid = update.effective_user.id
    if uid in g.players:
        return
    name = update.effective_user.full_name
    g.players[uid] = Player(user_id=uid, name=name)
    storage.ensure_user(uid, name)
    await send_group(ctx, chat_id, f"✅ {esc(name)} joined. Players: {len(g.players)}")

async def begin(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    g = get_game(chat_id)
    if not g or g.phase!='registration':
        return
    if len(g.players) < 3:
        return await send_group(ctx, chat_id, 'Need at least 3 players.')
    assign_roles_random(g)
    g.phase = 'night'
    # DM roles
    mafia_ids = [p.user_id for p in g.players.values() if is_mafia(p.role)]
    for p in g.players.values():
        role = p.role or '?'
        info = ROLE_INFO.get(role,'')
        await send_pm(ctx, p.user_id, f"🎭 <b>Your role:</b> <code>{esc(role)}</code>\n{esc(info)}")
    # reveal mafia partners
    if len(mafia_ids) >= 2:
        for m in mafia_ids:
            partners = [esc(g.players[x].name) for x in mafia_ids if x!=m]
            if partners:
                await send_pm(ctx, m, f"🤝 Your partner Mafia: {', '.join(partners)}")
    await send_group(ctx, chat_id, '🌙 <b>Night has fallen.</b> PM me your actions.')

async def status_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    g = get_game(chat_id)
    if not g:
        return
    await send_group(ctx, chat_id, f"{fmt_alive(g)}")

async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    if chat_id in GAMES:
        del GAMES[chat_id]
        await send_group(ctx, chat_id, '🛑 Game cancelled.')

# ---------- Night PM actions + Taglines to group ----------
async def pm_target(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat.type == ChatType.PRIVATE:
        return
    user = update.effective_user
    # Find the game(s) this player is in (simple: last game by memory)
    # For simplicity, we assume one active game per user; scan GAMES
    g = None
    for gg in GAMES.values():
        if user.id in gg.players and gg.phase=='night':
            g = gg; break
    if not g: return
    p = g.players[user.id]
    if p.role not in ('Don','Mafioso'):
        return await update.message.reply_text('Only Don/Mafioso can /target at night.')
    if not ctx.args:
        return await update.message.reply_text('Usage: /target <@user|id>')
    tgt = ctx.args[-1]
    # try parse id
    try:
        uid = int(tgt.replace('@',''))
    except:
        uid = None
    if uid is None or uid not in g.players or not g.players[uid].alive:
        return await update.message.reply_text('Invalid target.')
    if p.role == 'Don':
        g.don_target = uid
    else:
        g.mafia_targets.append(uid)
    # Tagline to group without revealing who acted
    tag = TAGLINES.get(p.role)
    if tag:
        await send_group(ctx, g.chat_id, tag)
    await update.message.reply_text(f'Target locked. ({uid})')

async def pm_save(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat.type == ChatType.PRIVATE: return
    g=None
    for gg in GAMES.values():
        if update.effective_user.id in gg.players and gg.phase=='night':
            g=gg; break
    if not g: return
    p=g.players[update.effective_user.id]
    if p.role!='Doctor': return await update.message.reply_text('Only Doctor can /save.')
    if not ctx.args: return await update.message.reply_text('Usage: /save <@user|id>')
    try: uid=int(ctx.args[-1].replace('@',''))
    except: uid=None
    if uid is None or uid not in g.players or not g.players[uid].alive:
        return await update.message.reply_text('Invalid target.')
    g.doctor_target = uid
    tag = TAGLINES.get('Doctor')
    if tag: await send_group(ctx, g.chat_id, tag)
    await update.message.reply_text('Save locked.')

async def pm_check(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat.type == ChatType.PRIVATE: return
    g=None
    for gg in GAMES.values():
        if update.effective_user.id in gg.players and gg.phase=='night':
            g=gg; break
    if not g: return
    p=g.players[update.effective_user.id]
    if p.role!='Detective': return await update.message.reply_text('Only Detective can /check.')
    if not ctx.args: return await update.message.reply_text('Usage: /check <@user|id>')
    try: uid=int(ctx.args[-1].replace('@',''))
    except: uid=None
    if uid is None or uid not in g.players: return await update.message.reply_text('Invalid target.')
    role = g.players[uid].role or '?'
    await update.message.reply_text(f'📝 Result: {role}')
    tag = TAGLINES.get('Detective')
    if tag: await send_group(ctx, g.chat_id, tag)

async def pm_shoot(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat.type == ChatType.PRIVATE: return
    g=None
    for gg in GAMES.values():
        if update.effective_user.id in gg.players and gg.phase=='night':
            g=gg; break
    if not g: return
    p=g.players[update.effective_user.id]
    if p.role!='Detective': return await update.message.reply_text('Only Detective can /shoot.')
    if not ctx.args: return await update.message.reply_text('Usage: /shoot <@user|id>')
    try: uid=int(ctx.args[-1].replace('@',''))
    except: uid=None
    if uid is None or uid not in g.players or not g.players[uid].alive:
        return await update.message.reply_text('Invalid target.')
    g.detective_action=('shoot', uid)
    tag = TAGLINES.get('Detective')
    if tag: await send_group(ctx, g.chat_id, tag)
    await update.message.reply_text('Shot queued.')

async def endnight(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    # host can force end night with /endnight
    chat_id = update.effective_chat.id
    g = get_game(chat_id)
    if not g or g.phase!='night': return
    out = apply_night(g)
    killed = out['killed']
    saved = out['saved']
    # Saved target: DO NOT ask last words
    if saved is not None:
        await send_group(ctx, chat_id, f'🛡️ Someone was saved last night.')
    if killed is not None:
        if g.players.get(killed) and g.players[killed].alive:
            g.players[killed].alive=False
            await send_group(ctx, chat_id, f'☠️ A body was found in the morning.')
            # Open last words window for the victim
            g.last_words_deadline[killed]= time.time()+60
            await send_pm(ctx, killed, 'You are dead. Send me your LAST MESSAGE within 60 seconds; I will forward it to the group as a separate post.')
    # reset night actions
    g.don_target=None; g.mafia_targets.clear(); g.doctor_target=None; g.detective_action=None
    # Win check
    w = general_win_check(g)
    if w:
        await end_game(ctx, g, w)
        return
    # Move to Day
    g.phase='day'
    g.day_votes.clear()
    await send_group(ctx, chat_id, '🌤️ <b>Day begins.</b> Use /vote <id> to nominate. Voting runs for 45s.')
    asyncio.create_task(run_day_vote_timer(ctx, g))

# Forward last words if within deadline
async def dm_catch_all(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.type != ChatType.PRIVATE: return
    user_id = update.effective_user.id
    now = time.time()
    for g in GAMES.values():
        if user_id in g.last_words_deadline and now <= g.last_words_deadline[user_id]:
            # Save and forward immediately
            text = update.message.text_html or update.message.text or '(no text)'
            g.saved_last_words[user_id]=text
            await ctx.bot.send_message(g.chat_id, f'💬 <b>Last words</b> from <b>{esc(g.players[user_id].name)}</b>:\n{text}', parse_mode=ParseMode.HTML)
            # prevent reuse
            del g.last_words_deadline[user_id]
            return

async def run_day_vote_timer(ctx: ContextTypes.DEFAULT_TYPE, g: Game):
    await asyncio.sleep(VOTE_SECONDS)
    # pick top candidate
    tally = {}
    for _, tgt in g.day_votes.items():
        tally[tgt]=tally.get(tgt,0)+1
    if not tally:
        await send_group(ctx, g.chat_id, 'No votes. No lynch today.')
        g.phase='night'
        await send_group(ctx, g.chat_id, '🌙 Night falls. PM actions open.')
        return
    top = max(tally.items(), key=lambda x: x[1])[0]
    g.lynch_candidate = top
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton('👍', callback_data=f'lynch_yes'),
        InlineKeyboardButton('👎', callback_data=f'lynch_no'),
    ]])
    await send_group(ctx, g.chat_id, f'⚖️ <b>Lynch poll opened for:</b> {esc(g.players[top].name)} — 45s')
    msg = await ctx.bot.send_message(g.chat_id, 'Vote now: 👍 or 👎', reply_markup=kb)
    # wait 45s then close
    await asyncio.sleep(POLL_SECONDS)
    yes = len(g.lynch_yes); no = len(g.lynch_no)
    g.lynch_yes.clear(); g.lynch_no.clear()
    if yes > no and g.players[top].alive:
        g.players[top].alive=False
        await send_group(ctx, g.chat_id, f'🔨 {esc(g.players[top].name)} was lynched.')
    else:
        await send_group(ctx, g.chat_id, f'⏳ Lynching cancelled.')
    # win check
    w = general_win_check(g)
    if w:
        await end_game(ctx, g, w)
        return
    # Next night
    g.phase='night'
    await send_group(ctx, g.chat_id, '🌙 Night falls. PM actions open.')

async def vote(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    g = get_game(chat_id)
    if not g or g.phase!='day': return
    voter = update.effective_user.id
    if not ctx.args: return
    try: uid = int(ctx.args[-1].replace('@',''))
    except: return
    if uid not in g.players or not g.players[uid].alive: return
    g.day_votes[voter]=uid
    await update.message.reply_text('Vote recorded.')

async def lynch_buttons(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    # find game by chat
    chat_id = query.message.chat_id
    g = get_game(chat_id)
    if not g or g.phase!='day' or not g.lynch_candidate: return
    uid = query.from_user.id
    if query.data=='lynch_yes':
        g.lynch_yes.add(uid); g.lynch_no.discard(uid)
    elif query.data=='lynch_no':
        g.lynch_no.add(uid); g.lynch_yes.discard(uid)

# ---------- Game end ----------
def align_players_block(g: Game) -> str:
    # monospace aligned list of players with roles
    rows = []
    for p in g.players.values():
        name = p.name
        role = p.role or '?'
        state = 'Alive' if p.alive else 'Dead'
        rows.append((name, role, state))
    # compute widths
    w1 = max(len(x[0]) for x in rows) if rows else 4
    w2 = max(len(x[1]) for x in rows) if rows else 4
    out = ["Name".ljust(w1)+"  "+"Role".ljust(w2)+"  State"]
    out.append("-"*(w1+w2+8))
    for name, role, state in rows:
        out.append(name.ljust(w1)+"  "+role.ljust(w2)+"  "+state)
    return "\n".join(out)

async def end_game(ctx: ContextTypes.DEFAULT_TYPE, g: Game, winner: str):
    g.phase='ended'
    # award xp: +10 all alive+dead who participated; +20 extra for winners
    participants = list(g.players.keys())
    for uid in participants:
        storage.add_xp_and_maybe_level(uid, 10)
    # figure winning faction membership
    for p in g.players.values():
        if (winner=='Mafia' and is_mafia(p.role)) or (winner=='Town' and is_town(p.role)):
            storage.add_xp_and_maybe_level(p.user_id, 20)
            storage.add_win(p.user_id)
            storage.add_season_win(p.user_id)
    # level-up PMs
    for uid in participants:
        lvl = storage.add_xp_and_maybe_level(uid, 0)  # re-read level without change
        # we already applied; we just check their current level info
    # Final banner (text-only mid-game; final may include GIF)
    block = align_players_block(g)
    title = f"🏆 <b>{winner} Victory!</b>"
    text = title + "\n\n<pre>"+html.escape(block)+"</pre>"
    if os.getenv('FINAL_WIN_GIF'):
        try:
            await ctx.bot.send_animation(g.chat_id, os.getenv('FINAL_WIN_GIF'), caption=text, parse_mode=ParseMode.HTML)
        except Exception:
            await send_group(ctx, g.chat_id, text)
    else:
        await send_group(ctx, g.chat_id, text)
    # Ask for notifications for future games in this chat
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton('Yes🛎', callback_data='notif_yes'),
        InlineKeyboardButton('No ❌', callback_data='notif_no'),
    ]])
    await ctx.bot.send_message(g.chat_id, 'Should I notify here when a new game starts?', reply_markup=kb)
    # Maybe announce season rollover
    new_season = storage.rollover_if_year_changed()
    if new_season:
        # show last season's top 5
        last_year = str(int(new_season)-1)
        top = storage.top5_for_season(last_year)
        if top:
            lines=[f"🏅 <b>Top 5 — {last_year}</b>"]
            users = storage.get_json('users')
            for i,(uid,wins) in enumerate(top, start=1):
                name = users.get(str(uid),{}).get('name', str(uid))
                lines.append(f"{i}. {html.escape(name)} — {wins} wins")
            await send_group(ctx, g.chat_id, "\n".join(lines))
    # cleanup game
    del GAMES[g.chat_id]

async def notif_choice(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    chat_id = q.message.chat_id
    if q.data=='notif_yes':
        storage.set_chat_notify(chat_id, True)
        await q.edit_message_text('✅ Notifications enabled for this chat.')
    elif q.data=='notif_no':
        storage.set_chat_notify(chat_id, False)
        await q.edit_message_text('❌ Notifications disabled for this chat.')

async def leaderboard(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    users = storage.get_json('users')
    arr = []
    for uid, u in users.items():
        arr.append((int(uid), u.get('wins',0), u.get('xp',0), u.get('level',1), u.get('ruby',0), u.get('name','')))
    arr.sort(key=lambda x: (-x[1], -x[2]))
    lines=["🏆 <b>Global Leaderboard</b>", "Rank  Wins  XP   Lvl  💎   Name", "-----------------------------------"]
    for i,(uid,wins,xp,lvl,ruby,name) in enumerate(arr[:20], start=1):
        lines.append(f"{i:>4}  {wins:>4}  {xp:>4}  {lvl:>3}  {ruby:>3}  {html.escape(name)}")
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

async def leaderboard_here(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    g=get_game(update.effective_chat.id)
    if not g: return await update.message.reply_text('No game context; global: /leaderboard')
    users = storage.get_json('users')
    chat_players = [p.user_id for p in g.players.values()]
    arr = []
    for uid in chat_players:
        u = users.get(str(uid), {})
        arr.append((uid, u.get('wins',0), u.get('xp',0), u.get('level',1), u.get('ruby',0), u.get('name','')))
    arr.sort(key=lambda x: (-x[1], -x[2]))
    lines=["🏆 <b>Leaderboard (This Game)</b>", "Rank  Wins  XP   Lvl  💎   Name", "-----------------------------------"]
    for i,(uid,wins,xp,lvl,ruby,name) in enumerate(arr, start=1):
        lines.append(f"{i:>4}  {wins:>4}  {xp:>4}  {lvl:>3}  {ruby:>3}  {html.escape(name)}")
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)

async def vote_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await vote(update, ctx)

async def endnight_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await endnight(update, ctx)

async def broadcast(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    if not ctx.args: return
    text = ' '.join(ctx.args)
    for chat_id in storage.list_sub_chats():
        try:
            await ctx.bot.send_message(chat_id, text)
        except Exception:
            pass
    await update.message.reply_text('Broadcast sent.')

def main():
    app = ApplicationBuilder().token(BOT_TOKEN).rate_limiter(AIORateLimiter()).build()
    app.add_handler(CommandHandler('startgame', startgame))
    app.add_handler(CommandHandler('join', join))
    app.add_handler(CommandHandler('begin', begin))
    app.add_handler(CommandHandler('status', status_cmd))
    app.add_handler(CommandHandler('cancel', cancel))
    app.add_handler(CommandHandler('leaderboard', leaderboard))
    app.add_handler(CommandHandler('leaderboard_here', leaderboard_here))
    app.add_handler(CommandHandler('vote', vote_cmd))
    app.add_handler(CommandHandler('endnight', endnight_cmd))
    app.add_handler(CommandHandler('broadcast', broadcast))
    # PM actions
    app.add_handler(CommandHandler('target', pm_target))
    app.add_handler(CommandHandler('save', pm_save))
    app.add_handler(CommandHandler('check', pm_check))
    app.add_handler(CommandHandler('shoot', pm_shoot))
    # Catch all PM text for last words
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, dm_catch_all))
    # Buttons
    app.add_handler(CallbackQueryHandler(lynch_buttons, pattern='^lynch_'))
    app.add_handler(CallbackQueryHandler(notif_choice, pattern='^notif_'))
    app.run_polling()

if __name__ == '__main__':
    main()
