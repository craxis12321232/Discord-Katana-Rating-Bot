import discord
from discord.ext import commands
import sqlite3
import atexit
import os
from dotenv import load_dotenv
import asyncio
from discord import ui  # ← لدعم الأزرار التفاعلية

# ---------- تحميل المتغيرات من ملف .env ----------
load_dotenv()  # يقرأ من ملف .env (يجب أن يكون موجودًا في نفس المجلد)

# ---------- إعداد البوت ----------
intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ---------- قاعدة البيانات ----------
conn = sqlite3.connect("ratings.db", check_same_thread=False)
c = conn.cursor()

c.execute('''CREATE TABLE IF NOT EXISTS ratings (
                user_id INTEGER PRIMARY KEY,
                rating_sum INTEGER DEFAULT 0,
                rating_count INTEGER DEFAULT 0
            )''')

# جدول احتياطي اختياري (لحفظ نسخة قبل الحذف)
c.execute('''CREATE TABLE IF NOT EXISTS ratings_backup (
                user_id INTEGER,
                rating_sum INTEGER,
                rating_count INTEGER
            )''')
conn.commit()


# دالة لإغلاق قاعدة البيانات عند الإيقاف
def close_db():
    conn.close()
    print("✅ تم إغلاق قاعدة البيانات بنجاح")


atexit.register(close_db)

# ---------- الإعدادات ----------
ADMIN_ROLE_ID = 1402400326916640989  # 🟢 ID رتبة الإدارة
MEMBER_ROLE_ID = 1316044526418133003  # 🟢 ID رتبة الأعضاء المصرح لهم بالتقييم
ALLOWED_CHANNEL_ID = 1416763881199767563  # 🟢 ID القناة المخصصة للأوامر

# 🔴 👇 رتب مسموح لها باستخدام !reset (يمكنك إضافة أكثر من رتبة)
RESET_ROLES_IDS = [
    1316044420415754270,  # ← رتبة المدير العام (Admin)
    1409094315908796456,  # ← رتبة المالك (Owner)
    1409095965016854588,  # ← رتبة "فريق الصيانة"
]

# 🔴 👇 حدد رابط الصورة هنا (استخدم الرابط المباشر للصورة) 👇
# 💡 مثال: https://i.imgur.com/yourlogo.png (PNG شفافة، 128x128 بكسل)
FOOTER_IMAGE_URL = "https://images-ext-1.discordapp.net/external/QuWLqO_mxo0IzLzfaM0V_4XJmSFF33K-R5qRevL9uR0/%3Fsize%3D1024/https/cdn.discordapp.com/icons/353644155219738624/67a2bc8bc45a2f46bba63b9ea9fbad19.png?format=webp&quality=lossless&width=320&height=320"  # ← 🚨 استبدل هذا برابط صورتك!

# 🗡️ اسم النظام (سيظهر في تذييل كل إيمبديت)
SYSTEM_NAME = "Katana"


# ---------- دالة مشتركة لإضافة التذييل إلى أي Embed ----------
def set_common_footer(embed):
    """تضيف تذييلاً مشتركاً لكل Embed يحتوي على الصورة والنص"""
    embed.set_footer(
        text=f"{SYSTEM_NAME} - نظام التقييم الإداري",
        icon_url=FOOTER_IMAGE_URL
    )
    return embed


# ---------- فئة التأكيد بالزرّين (View) ----------
class ResetConfirmView(ui.View):
    def __init__(self, author_id):
        super().__init__(timeout=30)
        self.author_id = author_id
        self.confirmed = False

    @ui.button(label="✅ نعم", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ هذا الزر ليس لك!", ephemeral=True)
            return

        # تعطيل جميع الأزرار
        for item in self.children:
            item.disabled = True

        # حذف جميع التقييمات
        c.execute("DELETE FROM ratings")
        conn.commit()
        affected_count = c.rowcount

        # تحديث الرسالة
        embed = discord.Embed(
            title="🗑️ تم إعادة الضبط بنجاح!",
            description=f"تم حذف **{affected_count}** سجل تقييم من قاعدة البيانات.\n\nجميع التقييمات الآن مسحوتة.\nسيتم إعادة تسجيل الأعضاء عند منحهم رتبة الإدارة مجددًا.",
            color=discord.Color.green()
        )
        set_common_footer(embed)
        await interaction.response.edit_message(embed=embed, view=self)
        self.confirmed = True

    @ui.button(label="❌ لا", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("❌ هذا الزر ليس لك!", ephemeral=True)
            return

        # تعطيل جميع الأزرار
        for item in self.children:
            item.disabled = True

        # تحديث الرسالة
        embed = discord.Embed(
            title="🛑 تم الإلغاء",
            description="لم يتم تنفيذ إعادة الضبط.",
            color=discord.Color.blue()
        )
        set_common_footer(embed)
        await interaction.response.edit_message(embed=embed, view=self)


# ---------- أحداث ----------
@bot.event
async def on_ready():
    print(f"✅ {bot.user} جاهز للعمل")


@bot.event
async def on_member_update(before, after):
    """عند تحديث أدوار العضو: إذا حصل على رتبة الإدارة → أضفه للقاعدة"""
    role = discord.utils.get(after.guild.roles, id=ADMIN_ROLE_ID)
    if role in after.roles and role not in before.roles:
        c.execute("INSERT OR IGNORE INTO ratings (user_id) VALUES (?)", (after.id,))
        conn.commit()
        print(f"🆕 تم إضافة {after.display_name} إلى قاعدة التقييمات.")


# ---------- دوال المساعدة ----------
def check_channel(ctx):
    return ctx.channel.id == ALLOWED_CHANNEL_ID


def is_member(ctx):
    """يتأكد أن الشخص عنده رتبة الأعضاء فقط"""
    role = discord.utils.get(ctx.guild.roles, id=MEMBER_ROLE_ID)
    return role in ctx.author.roles


# ---------- أوامر البوت ----------
@bot.command()
@commands.cooldown(1, 600, commands.BucketType.user)
async def rate(ctx, member: discord.Member, points: int):
    """تقييم إداري"""
    if not check_channel(ctx):
        embed = discord.Embed(
            title="🚫 خطأ",
            description="لا يمكنك استخدام هذا الأمر إلا في القناة المخصصة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    if not is_member(ctx):
        embed = discord.Embed(
            title="🚫 غير مسموح",
            description="فقط الأعضاء المصرح لهم يمكنهم إعطاء التقييم.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    if ctx.author == member:
        embed = discord.Embed(
            title="❌ خطأ",
            description="لا يمكنك تقييم نفسك!",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    if member.bot:
        embed = discord.Embed(
            title="❌ خطأ",
            description="لا يمكنك تقييم البوتات!",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    if not (-10 <= points <= 10):
        embed = discord.Embed(
            title="❌ خطأ",
            description="يجب أن تكون النقاط بين -10 و+10.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    c.execute("SELECT user_id FROM ratings WHERE user_id=?", (member.id,))
    if not c.fetchone():
        embed = discord.Embed(
            title="❌ خطأ",
            description="هذا العضو ليس ضمن الإدارة. تأكد أنه يملك رتبة الإدارة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    c.execute("UPDATE ratings SET rating_sum = rating_sum + ?, rating_count = rating_count + 1 WHERE user_id=?",
              (points, member.id))
    conn.commit()

    embed = discord.Embed(
        title="✅ تم التقييم",
        description=f"تم تقييم {member.mention} بـ **{points}** نقاط.",
        color=discord.Color.green()
    )
    set_common_footer(embed)
    await ctx.send(embed=embed)


@rate.error
async def rate_error(ctx, error):
    if isinstance(error, commands.CommandOnCooldown):
        minutes = int(error.retry_after // 60)
        seconds = int(error.retry_after % 60)
        embed = discord.Embed(
            title="⏳ انتظر قليلًا",
            description=f"يمكنك استخدام أمر التقييم مرة أخرى بعد **{minutes} دقيقة و {seconds} ثانية**.",
            color=discord.Color.orange()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)


@bot.command()
async def score(ctx, member: discord.Member):
    """عرض تقييم عضو معين"""
    if not check_channel(ctx):
        embed = discord.Embed(
            title="🚫 خطأ",
            description="لا يمكنك استخدام هذا الأمر إلا في القناة المخصصة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    c.execute("SELECT rating_sum, rating_count FROM ratings WHERE user_id=?", (member.id,))
    row = c.fetchone()

    if row and row[1] > 0:
        average = row[0] / row[1]
        stars = "⭐" * min(5, round(average / 2)) + "☆" * (5 - min(5, round(average / 2)))
        embed = discord.Embed(
            title=f"📊 تقييم {member.display_name}",
            description=f"🔹 مجموع النقاط: **{row[0]}**\n🔹 عدد التقييمات: **{row[1]}**\n🔹 التقييم الكلي: **{average:.2f}**\n\n{stars}",
            color=discord.Color.blue()
        )
    else:
        embed = discord.Embed(
            title="❌ لا يوجد بيانات",
            description="هذا العضو غير مسجل كإداري أو لم يتم تقييمه بعد.",
            color=discord.Color.red()
        )

    set_common_footer(embed)
    await ctx.send(embed=embed)


@bot.command()
async def top_admins(ctx):
    """عرض أفضل الإداريين حسب التقييم الكلي"""
    if not check_channel(ctx):
        embed = discord.Embed(
            title="🚫 خطأ",
            description="لا يمكنك استخدام هذا الأمر إلا في القناة المخصصة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    c.execute("""
        SELECT user_id, rating_sum, rating_count 
        FROM ratings 
        WHERE rating_count > 0 
        ORDER BY CAST(rating_sum AS REAL) / rating_count DESC 
        LIMIT 5
    """)
    rows = c.fetchall()

    embed = discord.Embed(
        title="🏆 أفضل الإداريين حسب التقييم الكلي",
        color=discord.Color.gold()
    )

    for i, (user_id, rating_sum, rating_count) in enumerate(rows, start=1):
        member = bot.get_user(user_id)
        name = member.display_name if member else f"عضو سابق (ID: {user_id})"
        avg = rating_sum / rating_count
        stars = "⭐" * min(5, round(avg / 2)) + "☆" * (5 - min(5, round(avg / 2)))

        embed.add_field(
            name=f"{i}. {name}",
            value=f"🔹 التقييم الكلي: **{avg:.2f}**\n{stars}",
            inline=False
        )

    set_common_footer(embed)
    await ctx.send(embed=embed)


@bot.command(name="اوامر")
async def commands_list(ctx):
    """عرض جميع أوامر البوت"""
    if not check_channel(ctx):
        embed = discord.Embed(
            title="🚫 خطأ",
            description="لا يمكنك استخدام هذا الأمر إلا في القناة المخصصة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    embed = discord.Embed(
        title="🤖 قائمة أوامر البوت",
        description="كل الأوامر المتاحة مع وصفها:",
        color=discord.Color.dark_teal()
    )
    embed.set_thumbnail(url=bot.user.avatar.url if bot.user.avatar else discord.Embed.Empty)

    embed.add_field(
        name="⭐ !rate @عضو عدد_النقاط",
        value="إعطاء تقييم بعدد نقاط لإداري معين. (فقط الأعضاء المصرح لهم)\n📌 النقاط بين -10 و+10",
        inline=False
    )

    embed.add_field(
        name="📊 !score @عضو",
        value="عرض مجموع نقاط التقييم لعضو إداري وحساب التقييم الكلي مع نجوم.",
        inline=False
    )

    embed.add_field(
        name="🏆 !top_admins",
        value="عرض أفضل 5 إداريين حسب التقييم الكلي مع نجوم.",
        inline=False
    )

    embed.add_field(
        name="🔁 !reset",
        value="إعادة ضبط جميع التقييمات في السيرفر (للرتب المخصصة فقط).",
        inline=False
    )

    embed.add_field(
        name="📜 !اوامر",
        value="عرض هذه القائمة من جديد.",
        inline=False
    )

    embed.set_footer(
        text=f"تم الطلب من: {ctx.author.display_name}",
        icon_url=ctx.author.avatar.url if ctx.author.avatar else None
    )
    set_common_footer(embed)

    await ctx.send(embed=embed)


# ======== أمر !reset الجديد بالأزرار ========
@bot.command(name="reset")
async def reset_ratings(ctx):
    """إعادة ضبط جميع التقييمات في السيرفر (مطلوب صلاحية خاصة)"""
    if not check_channel(ctx):
        embed = discord.Embed(
            title="🚫 خطأ",
            description="لا يمكنك استخدام هذا الأمر إلا في القناة المخصصة.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    # التحقق من أن المستخدم لديه أحد الرتب المسموح بها
    has_permission = any(
        discord.utils.get(ctx.guild.roles, id=role_id) in ctx.author.roles
        for role_id in RESET_ROLES_IDS
    )

    if not has_permission:
        embed = discord.Embed(
            title="🔒 غير مصرح لك",
            description="ليس لديك الصلاحية لاستخدام هذا الأمر. فقط الأعضاء ذوو الرتب المخصصة يمكنهم إعادة الضبط.",
            color=discord.Color.red()
        )
        set_common_footer(embed)
        await ctx.send(embed=embed)
        return

    # إنشاء الإيمبديت مع الأزرار
    embed = discord.Embed(
        title="⚠️ تحذير: إعادة ضبط كامل!",
        description=(
            "**هل أنت متأكد أنك تريد حذف جميع التقييمات في السيرفر؟**\n"
            "هذا الإجراء **لا يمكن التراجع عنه**.\n"
            "اضغط على أحد الأزرار أدناه للتأكيد أو الإلغاء."
        ),
        color=discord.Color.orange()
    )
    set_common_footer(embed)

    view = ResetConfirmView(ctx.author.id)
    message = await ctx.send(embed=embed, view=view)

    # انتظر حتى يضغط المستخدم أو ينتهي الوقت
    await view.wait()


# ---------- تشغيل البوت ----------
bot.run(os.getenv("DISCORD_TOKEN"))