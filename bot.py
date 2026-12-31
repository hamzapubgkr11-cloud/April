import discord
from discord.ext import commands
from gtts import gTTS
import edge_tts
import asyncio
import os
import re
import random
import tempfile
import traceback
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from concurrent.futures import ThreadPoolExecutor

# ─────────────────────────────────────────────
#  خادم Keep-Alive — يمنع الخمول
# ─────────────────────────────────────────────
class _PingHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"April is alive!")

    def log_message(self, *args):
        pass  # إخفاء سجلات الطلبات من الكونسول


def _run_keep_alive():
    port_env = os.getenv("PORT")
    ports = []
    if port_env and port_env.isdigit():
        ports.append(int(port_env))
    ports.extend([5000, 3000, 4000, 6000, 7000])

    for port in ports:
        try:
            server = HTTPServer(("0.0.0.0", port), _PingHandler)
            print(f"🌐 Keep-Alive يعمل على المنفذ {port}")
            server.serve_forever()
            break
        except OSError:
            continue


threading.Thread(target=_run_keep_alive, daemon=True).start()

# ─────────────────────────────────────────────
#  تحميل Opus
# ─────────────────────────────────────────────
if not discord.opus.is_loaded():
    for lib in ("libopus.so.0", "libopus.so", "opus", "libopus-0.dll"):
        try:
            discord.opus.load_opus(lib)
            print(f"✅ Opus محمّلة: {lib}")
            break
        except Exception:
            continue
    if not discord.opus.is_loaded():
        print("⚠️ تعذّر تحميل Opus تلقائياً")

# ─────────────────────────────────────────────
#  ثوابت الصوت والمالك
# ─────────────────────────────────────────────
OWNER_ID = 639803549970071562

VOICE_GOOGLE = "google"
VOICE_SIRI   = "siri"
VOICE_SALMA  = "salma"
VOICE_FATIMA = "fatima"

VOICE_PROFILES = {
    VOICE_GOOGLE: {"label": "🌐 غوغل (Google Translate)", "engine": "gtts", "voice": None},
    VOICE_SIRI:   {"label": "🍎 سيري — زارية (سعودي)",   "engine": "edge", "voice": "ar-SA-ZariyahNeural"},
    VOICE_SALMA:  {"label": "🇪🇬 سلمى (مصري)",            "engine": "edge", "voice": "ar-EG-SalmaNeural"},
    VOICE_FATIMA: {"label": "🇦🇪 فاطمة (إماراتي)",         "engine": "edge", "voice": "ar-AE-FatimaNeural"},
}

VOICE_LABELS = {k: v["label"] for k, v in VOICE_PROFILES.items()}

# ─────────────────────────────────────────────
#  إعدادات البوت
# ─────────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)
executor = ThreadPoolExecutor(max_workers=2)

guild_voice:     dict[int, str]   = {}
guild_speed:     dict[int, float] = {}
welcome_enabled: dict[int, bool]  = {}
nicknames:       dict[int, str]   = {}

SPECIFIC_REPLIES = {
    "من تحبين": "أُحِبّ حَنّوْ، هِيَ قَلْبِي وَرُوحِي",
    "من لعزيز": "لَعْزِيز وَاحِد بَسْ بِالدُّنْيَا، هُوَ سْبَايْدَر",
    "من رنا":   "أَقْرَبُ النَّاسِ إِلَىْ قَلْبِي رَّنَاْ أَخْسَغَاْمْ مَجَرَّتْنَاْ",
}

RANDOM_REPLIES = [
    "لَّبِّيْهْ",
    "شُوْ بِّدَّكْ",
    "مَاْنِيْ فَاْضْيَهْ لَكْ",
    "خَيْرْ",
    "تَبًّاْ لَكْ وَلِأَمْثَاْلِكْ",
    "نَعَمْ",
    "حِلْ عَنِّيْ",
]

# ─────────────────────────────────────────────
#  فحص المالك الخفي
# ─────────────────────────────────────────────
def is_owner():
    async def predicate(ctx):
        return ctx.author.id == OWNER_ID
    return commands.check(predicate)


@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, (commands.CheckFailure, commands.CommandNotFound)):
        return
    raise error

# ─────────────────────────────────────────────
#  تهيئة نطق وهجاء العربية
# ─────────────────────────────────────────────
_ARABIC_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0655]")
_TATWEEL = re.compile(r"\u0640+")
_EMOJI_PATTERN = re.compile(
    r"[\U0001F300-\U0001FAFF\U00002600-\U000027BF]"
)
_MULTI_PUNCT = re.compile(r"([!?.؟،])\1+")
_MULTI_SPACE = re.compile(r"\s+")

_PRONUNCIATION_MAP = {
    "tts": "تي تي إس",
    "ai": "إي آي",
    "lol": "لول",
    "ok": "أوكي",
    "discord": "ديسكورد",
}


def prepare_arabic_tts(text: str) -> str:
    """تهيئة النص العربي لتحسين الهجاء والوقوف الطبيعي في محركات TTS."""
    t = (text or "").strip()
    if not t:
        return ""

    t = _ARABIC_DIACRITICS.sub("", t)
    t = _TATWEEL.sub("", t)
    t = _EMOJI_PATTERN.sub(" ", t)

    def _replace_word(match):
        w = match.group(0).lower()
        return _PRONUNCIATION_MAP.get(w, match.group(0))

    t = re.sub(r"\b[A-Za-z]{2,}\b", _replace_word, t)
    t = _MULTI_PUNCT.sub(r"\1", t)
    t = t.replace("،", "، ").replace("؟", "؟ ")
    t = _MULTI_SPACE.sub(" ", t).strip()
    return t

# ─────────────────────────────────────────────
#  مولّدات الصوت
# ─────────────────────────────────────────────
def _gtts_generate(text: str, path: str) -> None:
    tts = gTTS(text=text, lang="ar")
    tts.save(path)


async def _edge_generate(text: str, path: str, rate: str, edge_voice: str) -> None:
    communicate = edge_tts.Communicate(text, edge_voice, rate=rate)
    await communicate.save(path)


def _speed_to_edge_rate(speed: float) -> str:
    pct = int((speed - 1.0) * 100)
    return f"+{pct}%" if pct >= 0 else f"{pct}%"


def _ffmpeg_opts(speed: float) -> dict:
    speed = max(0.5, min(2.0, speed))
    if abs(speed - 1.0) < 0.05:
        return {"before_options": "-nostdin", "options": "-vn"}

    filters = []
    remaining = speed
    while remaining > 2.0:
        filters.append("atempo=2.0")
        remaining /= 2.0
    while remaining < 0.5:
        filters.append("atempo=0.5")
        remaining /= 0.5
    filters.append(f"atempo={remaining:.2f}")

    return {
        "before_options": "-nostdin",
        "options": f"-vn -filter:a {','.join(filters)}",
    }

# ─────────────────────────────────────────────
#  دالة الكلام الموحّدة
# ─────────────────────────────────────────────
async def speak(guild: discord.Guild, text: str) -> None:
    if guild is None:
        return
    vc = guild.voice_client
    if vc is None or not vc.is_connected():
        print("[speak] البوت غير متصل")
        return

    clean_text = prepare_arabic_tts(text)
    if not clean_text:
        return

    voice = guild_voice.get(guild.id, VOICE_GOOGLE)
    profile = VOICE_PROFILES.get(voice, VOICE_PROFILES[VOICE_GOOGLE])
    speed = guild_speed.get(guild.id, 1.0)
    tmp_path = None

    try:
        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            tmp_path = f.name

        loop = asyncio.get_running_loop()

        if profile["engine"] == "edge":
            rate = _speed_to_edge_rate(speed)
            try:
                await _edge_generate(clean_text, tmp_path, rate, profile["voice"])
                ffmpeg = {"before_options": "-nostdin", "options": "-vn"}
            except Exception as edge_err:
                print(f"[speak] فشل edge-tts ({profile['voice']}): {edge_err} — تحويل إلى gTTS")
                await loop.run_in_executor(executor, _gtts_generate, clean_text, tmp_path)
                ffmpeg = _ffmpeg_opts(speed)
        else:
            await loop.run_in_executor(executor, _gtts_generate, clean_text, tmp_path)
            ffmpeg = _ffmpeg_opts(speed)

        if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) < 200:
            print(f"[speak] ملف الصوت فارغ أو غير مكتمل ({voice})")
            return

        print(f"[speak] {voice} | {speed}x | {os.path.getsize(tmp_path)}B | {clean_text[:40]}")

        if vc.is_playing() or vc.is_paused():
            vc.stop()
            await asyncio.sleep(0.25)

        done = asyncio.Event()

        def after_play(err):
            if err:
                print(f"[speak] خطأ تشغيل: {err}")
            asyncio.run_coroutine_threadsafe(_cleanup(tmp_path, done), loop)

        source = discord.FFmpegPCMAudio(tmp_path, **ffmpeg)
        vc.play(source, after=after_play)
        print("[speak] 🔊 يشتغل...")
        await done.wait()

    except Exception:
        print(f"[speak] خطأ:\n{traceback.format_exc()}")
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass


async def _cleanup(path: str, event: asyncio.Event) -> None:
    event.set()
    await asyncio.sleep(1)
    try:
        if path and os.path.exists(path):
            os.unlink(path)
    except Exception:
        pass

# ─────────────────────────────────────────────
#  أحداث البوت
# ─────────────────────────────────────────────
@bot.event
async def on_ready():
    print(f"✅ أبريل جاهزة! {bot.user} | {len(bot.guilds)} سيرفر | Opus={discord.opus.is_loaded()}")


@bot.event
async def on_voice_state_update(member, before, after):
    if member.bot:
        return
    guild = member.guild
    if before.channel is None and after.channel is not None:
        if not welcome_enabled.get(guild.id, False):
            return
        vc = guild.voice_client
        if not vc or not vc.is_connected():
            return
        nick = nicknames.get(member.id, member.display_name)
        greeting = random.choice([
            "تِفْ عَلَيْكْ",
            "أَهْلًا وَسَهْلًا وَمَرْحَبًا بِكَ",
            "وِلْكُمْ يَا عَسَلْ",
            "أَرْحِبْ يَاْ رِّمَّهْ",
            "وِلْكُمْ يَا مُزْ",
            "إِرْجَعْ مِنْ وِيْنْ جِيْتْ",
            "إِرْجَعْ وِيْنْ كُنْتْ",
            "لِيْشْ جَاْيْ",
            "شُوْ جَاْبَكْ",
        ])
        asyncio.create_task(speak(guild, f"{nick}، {greeting}"))


@bot.event
async def on_message(message: discord.Message):
    if message.author.bot:
        return
    await bot.process_commands(message)
    if message.guild is None:
        return
    content = message.content.strip()

    if content.startswith("/"):
        text = content[1:].strip()
        if not text:
            return
        nick = nicknames.get(message.author.id, message.author.display_name)
        asyncio.create_task(speak(message.guild, f"{nick} يقول {text}"))
        return

    if content.startswith("#ابريل"):
        question = content[len("#ابريل"):].strip()
        reply = next(
            (ans for kw, ans in SPECIFIC_REPLIES.items() if kw in question),
            random.choice(RANDOM_REPLIES),
        )
        asyncio.create_task(speak(message.guild, reply))

# ─────────────────────────────────────────────
#  أوامر القناة الصوتية
# ─────────────────────────────────────────────
@bot.command(name="join", aliases=["انضم"])
async def join(ctx):
    if ctx.author.voice is None:
        return await ctx.send("❌ يجب أن تكون في قناة صوتية أولاً.")
    ch = ctx.author.voice.channel
    if ctx.guild.voice_client:
        await ctx.guild.voice_client.move_to(ch)
    else:
        await ch.connect()
    await ctx.send(f"✅ انضممت إلى **{ch.name}**")


@bot.command(name="leave", aliases=["اخرج", "طلع"])
async def leave(ctx):
    vc = ctx.guild.voice_client
    if vc:
        await vc.disconnect()
        await ctx.send("👋 غادرت القناة.")
    else:
        await ctx.send("❌ لست في أي قناة.")


@bot.command(name="say", aliases=["قول", "قل"])
async def say(ctx, *, text: str):
    if not ctx.guild.voice_client or not ctx.guild.voice_client.is_connected():
        return await ctx.send("❌ استخدم `!join` أولاً.")
    await ctx.message.add_reaction("🔊")
    asyncio.create_task(speak(ctx.guild, text))


@bot.command(name="stop", aliases=["وقف", "سكت"])
async def stop(ctx):
    vc = ctx.guild.voice_client
    if vc and vc.is_playing():
        vc.stop()
        await ctx.send("⏹️ تم الإيقاف.")
    else:
        await ctx.send("❌ لا يوجد شيء يُشغَّل.")


@bot.command(name="test", aliases=["اختبار"])
async def test(ctx):
    if not ctx.guild.voice_client or not ctx.guild.voice_client.is_connected():
        return await ctx.send("❌ استخدم `!join` أولاً.")
    v = guild_voice.get(ctx.guild.id, VOICE_GOOGLE)
    s = guild_speed.get(ctx.guild.id, 1.0)
    await ctx.send(f"🔊 اختبار | الصوت: {VOICE_LABELS[v]} | السرعة: `{s}x`")
    asyncio.create_task(speak(ctx.guild, "مرحباً، أنا أبريل، الصوت يعمل بشكل صحيح"))

# ─────────────────────────────────────────────
#  أوامر الصوت والسرعة
# ─────────────────────────────────────────────
@bot.command(name="voice", aliases=["صوت", "الصوت"])
async def voice_cmd(ctx, choice: str = None):
    if choice is None:
        current = guild_voice.get(ctx.guild.id, VOICE_GOOGLE)
        return await ctx.send(
            f"🔊 الصوت الحالي: **{VOICE_LABELS[current]}**\n"
            "الخيارات: `!voice google` | `!voice siri` | `!voice salma` | `!voice fatima`"
        )
    choice = choice.lower().strip()
    mapping = {
        "google": VOICE_GOOGLE, "غوغل": VOICE_GOOGLE, "1": VOICE_GOOGLE,
        "siri":   VOICE_SIRI,   "سيري": VOICE_SIRI,   "زارية": VOICE_SIRI, "2": VOICE_SIRI,
        "salma":  VOICE_SALMA,  "سلمى": VOICE_SALMA,  "مصري": VOICE_SALMA,  "3": VOICE_SALMA,
        "fatima": VOICE_FATIMA, "فاطمة": VOICE_FATIMA, "إماراتي": VOICE_FATIMA, "4": VOICE_FATIMA,
    }
    if choice not in mapping:
        return await ctx.send("❌ خيارات الصوت: `google`، `siri`، `salma`، `fatima`")
    guild_voice[ctx.guild.id] = mapping[choice]
    await ctx.send(f"✅ تم تغيير الصوت إلى **{VOICE_LABELS[mapping[choice]]}**")


@bot.command(name="speed", aliases=["سرعة", "السرعة"])
async def speed_cmd(ctx, value: str = None):
    if value is None:
        current = guild_speed.get(ctx.guild.id, 1.0)
        return await ctx.send(
            f"⚡ السرعة الحالية: **{current}x**\n"
            f"لتغييرها: `!speed 0.75` أو `!speed 1.5` (النطاق: 0.5 – 2.0)"
        )
    try:
        spd = float(value)
    except ValueError:
        return await ctx.send("❌ أدخل رقماً مثل `0.75` أو `1.5`")
    if not (0.5 <= spd <= 2.0):
        return await ctx.send("❌ السرعة يجب أن تكون بين `0.5` و `2.0`")
    guild_speed[ctx.guild.id] = round(spd, 2)
    desc = "🐢 بطيء" if spd < 1.0 else ("▶️ عادي" if spd == 1.0 else ("⚡ سريع" if spd <= 1.5 else "🚀 سريع جداً"))
    await ctx.send(f"✅ السرعة الآن: **{spd}x** {desc}")

# ─────────────────────────────────────────────
#  أوامر الترحيب التلقائي
# ─────────────────────────────────────────────
@bot.command(name="welcome_on", aliases=["رحب", "ترحيب"])
@commands.has_permissions(manage_guild=True)
async def welcome_on(ctx):
    welcome_enabled[ctx.guild.id] = True
    await ctx.send(
        "✅ **الترحيب التلقائي مفعّل!**\n"
        "سأرحّب بكل من يدخل القناة الصوتية 🎙️\n"
        "*(يجب أن أكون في القناة باستخدام `!join`)*"
    )


@bot.command(name="welcome_off", aliases=["لا_ترحيب", "ايقاف_الترحيب"])
@commands.has_permissions(manage_guild=True)
async def welcome_off(ctx):
    welcome_enabled[ctx.guild.id] = False
    await ctx.send("🔕 **تم إيقاف الترحيب التلقائي.**")


@bot.command(name="welcome_status", aliases=["حالة_الترحيب"])
async def welcome_status(ctx):
    on = welcome_enabled.get(ctx.guild.id, False)
    await ctx.send(f"{'🟢 مفعّل' if on else '🔴 موقوف'} — الترحيب التلقائي")

# ─────────────────────────────────────────────
#  أوامر الكنى
# ─────────────────────────────────────────────
@bot.command(name="set_nick", aliases=["لقب"])
async def set_nick(ctx, member: discord.Member, *, name: str):
    nicknames[member.id] = name
    await ctx.send(f"✅ كنية **{name}** لـ {member.display_name}.")


@bot.command(name="nicks", aliases=["الكنى", "الالقاب"])
async def nicks(ctx):
    if not nicknames:
        return await ctx.send("📋 لا توجد كنى بعد.")
    lines = []
    for uid, name in nicknames.items():
        m = ctx.guild.get_member(uid)
        lines.append(f"• **{m.display_name if m else uid}** ← {name}")
    await ctx.send("📋 **الكنى المحفوظة:**\n" + "\n".join(lines))

# ─────────────────────────────────────────────
#  قائمة المساعدة
# ─────────────────────────────────────────────
@bot.command(name="help", aliases=["مساعدة", "أوامر", "اوامر"])
async def help_cmd(ctx):
    voice   = guild_voice.get(ctx.guild.id, VOICE_GOOGLE)
    speed   = guild_speed.get(ctx.guild.id, 1.0)
    welcome = welcome_enabled.get(ctx.guild.id, False)

    embed = discord.Embed(
        title="🌸 أبريل — قائمة الأوامر",
        color=discord.Color.from_rgb(255, 182, 193),
    )
    embed.add_field(
        name="🎙️ القناة الصوتية",
        value=(
            "`!join` / `!انضم` ← أدخل قناتي\n"
            "`!leave` / `!اخرج` ← اخرج من القناة\n"
            "`!stop` / `!سكت` ← أوقف التشغيل\n"
            "`!test` / `!اختبار` ← اختبر الصوت"
        ),
        inline=False,
    )
    embed.add_field(
        name="💬 التفاعل الصوتي",
        value=(
            "`/نصك` ← أقرأ رسالتك بصوتك\n"
            "`#ابريل سؤالك` ← أرد عليك بصوت\n"
            "`!say نص` / `!قل نص` ← أقرأ مباشرة"
        ),
        inline=False,
    )
    embed.add_field(
        name=f"🔊 الصوت والسرعة  —  {VOICE_LABELS[voice]}  |  {speed}x",
        value=(
            "`!voice google` ← 🌐 صوت غوغل\n"
            "`!voice siri`   ← 🍎 سيري (زارية)\n"
            "`!voice salma`  ← 🇪🇬 سلمى (مصري)\n"
            "`!voice fatima` ← 🇦🇪 فاطمة (إماراتي)\n"
            "`!speed 0.5` إلى `!speed 2.0` ← ضبط السرعة"
        ),
        inline=False,
    )
    embed.add_field(
        name=f"👋 الترحيب التلقائي  {'🟢 مفعّل' if welcome else '🔴 موقوف'}",
        value=(
            "`!welcome_on` / `!رحب` ← تفعيل\n"
            "`!welcome_off` / `!لا_ترحيب` ← إيقاف\n"
            "`!welcome_status` ← الحالة الحالية"
        ),
        inline=False,
    )
    embed.add_field(
        name="🏷️ الكنى",
        value=(
            "`!set_nick @مستخدم الاسم` / `!لقب` ← عيّن كنية\n"
            "`!nicks` / `!الكنى` ← اعرض الكنى"
        ),
        inline=False,
    )
    embed.add_field(
        name="💡 أسئلة `#ابريل` الخاصة",
        value=(
            "**من تحبين** ← تجيب عن حبّها ❤️\n"
            "**من لعزيز** ← تجيب عن العزيز 🕷️\n"
            "*أي سؤال* ← رد عشوائي 😄"
        ),
        inline=False,
    )
    embed.set_footer(text="البادئة: !  |  الأصوات: Google & Microsoft Neural")
    await ctx.send(embed=embed)

# ─────────────────────────────────────────────
#  أوامر المالك الخفية
# ─────────────────────────────────────────────
@bot.command(name="servers", hidden=True)
@is_owner()
async def servers(ctx):
    lines = [f"- {g.name} | ID: {g.id} | Members: {g.member_count}" for g in bot.guilds]
    text = f"Servers ({len(bot.guilds)}):\n" + ("\n".join(lines) if lines else "لا يوجد")

    for i in range(0, len(text), 1900):
        await ctx.author.send(text[i:i + 1900])

    if ctx.guild:
        try:
            await ctx.message.add_reaction("✅")
        except Exception:
            pass


@bot.command(name="channels", aliases=["قنوات", "الغرف"], hidden=True)
@is_owner()
async def list_channels(ctx, guild_id: int = None):
    guild = bot.get_guild(guild_id) if guild_id else ctx.guild
    if not guild:
        return await ctx.author.send("❌ لم يتم العثور على السيرفر.")

    me = guild.me
    text_channels = []
    voice_channels = []

    for ch in guild.text_channels:
        perms = ch.permissions_for(me)
        if perms.view_channel:
            send_mark = "✅" if perms.send_messages else "🔒 (قراءة فقط)"
            text_channels.append(f"• #{ch.name} {send_mark}")

    for ch in guild.voice_channels:
        perms = ch.permissions_for(me)
        if perms.view_channel:
            conn_mark = "🔊" if perms.connect else "🔒 (لا يمكن الدخول)"
            voice_channels.append(f"• {ch.name} {conn_mark}")

    lines = [f"📋 **قنوات سيرفر: {guild.name}** (ID: `{guild.id}`)\n"]

    lines.append("**💬 القنوات الكتابية:**")
    lines.extend(text_channels if text_channels else ["• لا توجد قنوات متاحة"])

    lines.append("\n**🎙️ القنوات الصوتية:**")
    lines.extend(voice_channels if voice_channels else ["• لا توجد قنوات متاحة"])

    full_text = "\n".join(lines)

    for i in range(0, len(full_text), 1900):
        await ctx.author.send(full_text[i:i + 1900])

    if ctx.guild:
        try:
            await ctx.message.add_reaction("✅")
        except Exception:
            pass

# ─────────────────────────────────────────────
#  تشغيل البوت
# ─────────────────────────────────────────────
token = os.getenv("DISCORD_TOKEN")
if not token:
    raise RuntimeError("❌ DISCORD_TOKEN غير موجود في متغيرات البيئة!")

bot.run(token)
