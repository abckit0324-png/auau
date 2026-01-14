# backup_member.py
# pip install -U discord.py Flask requests APScheduler python-dotenv

import os
import time
import sqlite3
import threading
from urllib.parse import urlencode

import requests
from flask import Flask, request

import discord
from discord import app_commands
from discord.ext import commands

from apscheduler.schedulers.background import BackgroundScheduler
from dotenv import load_dotenv

load_dotenv()

CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
REDIRECT_URI = os.getenv("REDIRECT_URI")  # 例: https://your-domain.com/backup_member
BOT_TOKEN = os.getenv("Token")            # JSと同じキー名に合わせる
DATABASE_FILE = os.getenv("DATABASE_FILE", "./database.db")
PORT = int(os.getenv("PORT", "5000"))

if not CLIENT_ID or not CLIENT_SECRET or not REDIRECT_URI or not BOT_TOKEN:
    raise RuntimeError("CLIENT_ID / CLIENT_SECRET / REDIRECT_URI / Token を .env に設定してね")

# ----------------------------
# SQLite
# ----------------------------
db_lock = threading.Lock()

def db_conn():
    con = sqlite3.connect(DATABASE_FILE, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con

con = db_conn()

def init_db():
    with db_lock:
        cur = con.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                access_token TEXT,
                refresh_token TEXT
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS call_limit (
                user_id TEXT PRIMARY KEY,
                last_call INTEGER
            )
        """)
        con.commit()

init_db()

# ----------------------------
# Discord API helpers
# ----------------------------
DISCORD_API = "https://discord.com/api"

def discord_token_exchange(code: str):
    url = f"{DISCORD_API}/oauth2/token"
    data = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    r = requests.post(url, data=data, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()

def discord_token_refresh(refresh_token: str):
    url = f"{DISCORD_API}/oauth2/token"
    data = {
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    r = requests.post(url, data=data, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()

def discord_get_me(access_token: str):
    url = f"{DISCORD_API}/users/@me"
    headers = {"Authorization": f"Bearer {access_token}"}
    r = requests.get(url, headers=headers, timeout=20)
    r.raise_for_status()
    return r.json()

def discord_add_guild_member(guild_id: str, user_id: str, access_token: str):
    # PUT /guilds/{guild.id}/members/{user.id}
    url = f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}"
    headers = {
        "Authorization": f"Bot {BOT_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {"access_token": access_token}
    r = requests.put(url, headers=headers, json=payload, timeout=20)
    return r.status_code

def discord_add_role(guild_id: str, user_id: str, role_id: str):
    url = f"{DISCORD_API}/guilds/{guild_id}/members/{user_id}/roles/{role_id}"
    headers = {"Authorization": f"Bot {BOT_TOKEN}"}
    # bodyは空でOK
    r = requests.put(url, headers=headers, json={}, timeout=20)
    return r.status_code

# ----------------------------
# Success HTML (JSのデザインをほぼそのまま)
# ----------------------------
SUCCESS_HTML = """<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>認証完了</title>
  <style>
    body {
      margin:0;
      height:100vh;
      display:flex;
      justify-content:center;
      align-items:center;
      background:linear-gradient(135deg, #ff9ecb, #7a57ff);
      font-family: "Segoe UI", Arial, sans-serif;
      color:#fff;
      overflow:hidden;
    }
    .bg-particle {
      position:absolute;
      width:200vmax;
      height:200vmax;
      background:radial-gradient(circle, rgba(255,255,255,0.25) 0%, rgba(255,255,255,0) 60%);
      animation: rotate 18s linear infinite;
      opacity:0.6;
    }
    @keyframes rotate {
      from { transform:rotate(0deg); }
      to { transform:rotate(360deg); }
    }
    .container {
      position:relative;
      padding:3rem 3.5rem;
      border-radius:30px;
      backdrop-filter: blur(25px);
      background:rgba(255,255,255,0.15);
      border:1px solid rgba(255,255,255,0.25);
      box-shadow:0 15px 40px rgba(0,0,0,0.25);
      text-align:center;
      animation: fadeIn 0.8s ease-out;
    }
    @keyframes fadeIn {
      from { transform:translateY(20px); opacity:0; }
      to { transform:translateY(0); opacity:1; }
    }
    .icon {
      font-size:3.5rem;
      margin-bottom:1rem;
      background:linear-gradient(145deg, #ffffff, #d1d1ff);
      width:80px;
      height:80px;
      display:flex;
      justify-content:center;
      align-items:center;
      border-radius:20px;
      color:#6a3cff;
      font-weight:bold;
      box-shadow:
        inset 3px 3px 6px rgba(0,0,0,0.1),
        inset -3px -3px 6px rgba(255,255,255,0.6),
        0 8px 20px rgba(128,66,255,0.3);
    }
    h1 {
      font-size:1.9rem;
      line-height:1.6;
      margin:0;
      margin-top:0.8rem;
      letter-spacing:1px;
      text-shadow:0 0 10px rgba(0,0,0,0.15);
    }
    .highlight {
      padding:4px 10px;
      border-radius:8px;
      background:linear-gradient(135deg, #e0d4ff, #b693ff);
      color:#4b1fc4;
      font-weight:bold;
      box-shadow:
        inset 2px 2px 5px rgba(255,255,255,0.7),
        inset -2px -2px 5px rgba(0,0,0,0.05);
    }
  </style>
</head>
<body>
  <div class="bg-particle"></div>
  <div class="container">
    <div class="icon">✓</div>
    <h1><span class="highlight">{username}</span> さんへ<br>ロールを付与しました！</h1>
  </div>
</body>
</html>
"""

# ----------------------------
# Flask (OAuth callback)
# ----------------------------
app = Flask(__name__)

@app.get("/backup_member")
def backup_member():
    code = request.args.get("code")
    state = request.args.get("state")
    if not code or not state:
        return ("Bad Request", 400)

    try:
        guild_id, role_id = str(state).split(":")
    except Exception:
        return ("Invalid State", 400)

    try:
        token_data = discord_token_exchange(code)
        access_token = token_data.get("access_token")
        refresh_token = token_data.get("refresh_token")

        me = discord_get_me(access_token)
        user_id = me.get("id")
        username = me.get("username") or "ユーザー"

        # DB保存
        with db_lock:
            con.execute(
                "INSERT OR REPLACE INTO users (id, access_token, refresh_token) VALUES (?, ?, ?)",
                (user_id, access_token, refresh_token),
            )
            con.commit()

        # ロール付与（失敗は無視）
        try:
            discord_add_role(guild_id, user_id, role_id)
        except Exception:
            pass

        return SUCCESS_HTML.format(username=username)

    except Exception:
        return ("認証に失敗しました", 400)

def run_flask():
    # 0.0.0.0 で公開
    app.run(host="0.0.0.0", port=PORT, debug=False)

# ----------------------------
# Token refresh job (24h)
# ----------------------------
def refresh_all_tokens():
    print("[SCHED] Refreshing all access tokens...")

    with db_lock:
        rows = con.execute("SELECT id, refresh_token FROM users").fetchall()

    for row in rows:
        uid = row["id"]
        rt = row["refresh_token"]

        if not rt:
            with db_lock:
                con.execute("DELETE FROM users WHERE id = ?", (uid,))
                con.commit()
            continue

        try:
            data = discord_token_refresh(rt)
            new_access = data.get("access_token")
            new_refresh = data.get("refresh_token", rt)

            with db_lock:
                con.execute(
                    "UPDATE users SET access_token = ?, refresh_token = ? WHERE id = ?",
                    (new_access, new_refresh, uid),
                )
                con.commit()
        except Exception as e:
            print(f"Failed to refresh token for user {uid}: {e}")
            with db_lock:
                con.execute("DELETE FROM users WHERE id = ?", (uid,))
                con.commit()

# ----------------------------
# Discord Bot
# ----------------------------
intents = discord.Intents.default()
intents.guilds = True
intents.members = True

bot = commands.Bot(command_prefix="!", intents=intents)

def is_admin(inter: discord.Interaction) -> bool:
    if not inter.guild or not inter.user:
        return False
    perms = inter.user.guild_permissions
    return perms.administrator

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    try:
        synced = await bot.tree.sync()
        print(f"Synced commands: {len(synced)}")
    except Exception as e:
        print("Sync failed:", e)

@bot.tree.command(name="button", description="認証ボタンを設置します（管理者のみ）")
@app_commands.describe(role="付与するロール")
async def button_cmd(interaction: discord.Interaction, role: discord.Role):
    if not is_admin(interaction):
        return await interaction.response.send_message("このコマンドは管理者のみ使用可能です。", ephemeral=True)

    state = f"{interaction.guild.id}:{role.id}"
    params = {
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "scope": "identify guilds.join",
        "state": state,
    }
    url = f"{DISCORD_API}/oauth2/authorize?{urlencode(params)}"

    embed = discord.Embed(
        title="認証",
        description="下の認証ボタンを押して認証を完了してください！",
        color=0xffc0cb,
    )
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="認証", style=discord.ButtonStyle.link, url=url))

    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message("バックアップパネルを設置しました！", ephemeral=True)

@bot.tree.command(name="call", description="保存済みメンバーを一括でサーバーに追加します（管理者のみ）")
async def call_cmd(interaction: discord.Interaction):
    if not is_admin(interaction):
        return await interaction.response.send_message("このコマンドは管理者のみ使用可能です。", ephemeral=True)

    user_id = str(interaction.user.id)
    now = int(time.time())

    # クールダウンチェック（1時間）
    with db_lock:
        row = con.execute("SELECT last_call FROM call_limit WHERE user_id = ?", (user_id,)).fetchone()

    if row and now - int(row["last_call"]) < 3600:
        remain = 3600 - (now - int(row["last_call"]))
        m, s = divmod(remain, 60)
        return await interaction.response.send_message(f"再使用まで {m}分{s}秒", ephemeral=True)

    await interaction.response.defer(ephemeral=True)

    with db_lock:
        users = con.execute("SELECT id, access_token FROM users").fetchall()

    added = already = failed = 0
    guild_id = str(interaction.guild.id)

    for u in users:
        uid = u["id"]
        at = u["access_token"]
        try:
            status = discord_add_guild_member(guild_id, uid, at)
            if status == 201:
                added += 1
            elif status == 204:
                already += 1
            else:
                failed += 1
        except Exception:
            failed += 1

    with db_lock:
        con.execute(
            "INSERT OR REPLACE INTO call_limit (user_id, last_call) VALUES (?, ?)",
            (user_id, now),
        )
        con.commit()

    embed = discord.Embed(title="メンバー追加結果", color=0x00ff7f)
    embed.add_field(name="追加人数", value=f"{added}人", inline=True)
    embed.add_field(name="参加済み", value=f"{already}人", inline=True)
    embed.add_field(name="失敗人数", value=f"{failed}人", inline=True)

    await interaction.followup.send(embed=embed, ephemeral=True)

@bot.tree.command(name="backupdata", description="現在のバックアップ人数を表示します（管理者のみ）")
async def backupdata_cmd(interaction: discord.Interaction):
    if not is_admin(interaction):
        return await interaction.response.send_message("このコマンドは管理者のみ使用可能です。", ephemeral=True)

    await interaction.response.defer(ephemeral=True)
    with db_lock:
        row = con.execute("SELECT COUNT(*) as count FROM users").fetchone()
    count = int(row["count"]) if row else 0

    embed = discord.Embed(title="バックアップ状況", color=0x87ceeb)
    embed.add_field(name="ユーザー数", value=f"{count}人", inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)

def main():
    # Flaskを別スレッドで起動
    t = threading.Thread(target=run_flask, daemon=True)
    t.start()
    print(f"OAuth callback server running on port {PORT}")

    # 24時間ごとに更新（JS: cron '0 0 * * *' 相当）
    scheduler = BackgroundScheduler()
    scheduler.add_job(refresh_all_tokens, "cron", hour=0, minute=0)
    scheduler.start()

    bot.run(BOT_TOKEN)

if __name__ == "__main__":
    main()
