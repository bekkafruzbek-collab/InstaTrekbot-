import asyncio
import os
import subprocess
import telebot
from telebot import types
import yt_dlp

try:
    from shazamio import Shazam
    HAS_SHAZAM = True
except ImportError:
    HAS_SHAZAM = False

BOT_TOKEN = os.getenv("BOT_TOKEN")
bot = telebot.TeleBot(BOT_TOKEN)

user_links = {}


def make_concert(input_path, output_path):
    subprocess.run(
        [
            "ffmpeg", "-y", "-threads", "4", "-i", input_path,
            "-af", "aecho=0.8:0.88:60|120:0.4|0.25",
            "-b:a", "128k",
            output_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def recognize_song(audio_path):
    if not HAS_SHAZAM:
        return None

    async def _run():
        shazam = Shazam()
        out = await shazam.recognize(audio_path)
        track = out.get("track")
        if track:
            title = track.get("title", "")
            subtitle = track.get("subtitle", "")
            return f"{subtitle} - {title}".strip(" -")
        return None

    try:
        return asyncio.run(_run())
    except Exception:
        return None


def download_full_song(query, out_base):
    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "outtmpl": f"{out_base}.%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "128",
        }],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([f"ytsearch1:{query}"])


@bot.message_handler(commands=["start"])
def send_welcome(message):
    bot.send_message(
        message.chat.id,
        "👋 Salom! Botga xush kelibsiz!\n\n"
        "🎬 Instagram yoki TikTok video havolasini yuboring — video va to'liq qo'shiqni tez olib beraman.\n"
        "🎵 Yoki istalgan qo'shiq/audio yuboring — darhol konsert effekti qo'shib beraman!",
    )


@bot.message_handler(content_types=["audio", "voice"])
def handle_audio(message):
    chat_id = message.chat.id
    status = bot.send_message(chat_id, "🎸 Konsert effekti qo'shilmoqda...")

    base_name = f"audio_{chat_id}_{message.message_id}"
    input_file = f"{base_name}_in.mp3"
    concert_file = f"{base_name}_concert.mp3"

    try:
        file_id = message.audio.file_id if message.audio else message.voice.file_id
        file_info = bot.get_file(file_id)
        downloaded = bot.download_file(file_info.file_path)

        with open(input_file, "wb") as f:
            f.write(downloaded)

        make_concert(input_file, concert_file)

        with open(concert_file, "rb") as f:
            bot.send_audio(chat_id, f, title="🎸 Konsert variant")
    except Exception as e:
        bot.send_message(chat_id, f"❌ Xatolik yuz berdi: {e}")
    finally:
        bot.delete_message(chat_id, status.message_id)
        for path in (input_file, concert_file):
            if os.path.exists(path):
                os.remove(path)


@bot.message_handler(func=lambda m: isinstance(m.text, str) and ("http://" in m.text or "https://" in m.text))
def handle_link(message):
    chat_id = message.chat.id
    user_links[chat_id] = message.text.strip()

    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("🎬 Videoni yuklash", callback_data="get_video"),
        types.InlineKeyboardButton("🎶 To'liq qo'shiqni topish", callback_data="get_music"),
        types.InlineKeyboardButton("🎸 To'liq qo'shiq (Konsert)", callback_data="get_concert"),
    )
    bot.send_message(chat_id, "👇 Kerakli bo'limni tanlang:", reply_markup=markup)


@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    chat_id = call.message.chat.id
    url = user_links.get(chat_id)
    bot.answer_callback_query(call.id)

    if not url:
        bot.send_message(chat_id, "⚠️ Avval Instagram yoki TikTok havolasini yuboring.")
        return

    status = bot.send_message(chat_id, "⚡ Tez tayyorlanmoqda...")

    base_name = f"media_{chat_id}"
    video_file = f"{base_name}.mp4"
    short_audio = f"{base_name}_short.mp3"
    full_base = f"{base_name}_full"
    full_audio = f"{full_base}.mp3"
    concert_file = f"{base_name}_concert.mp3"

    try:
        if call.data == "get_video":
            ydl_opts = {
                "format": "mp4/best",
                "outtmpl": video_file,
                "quiet": True,
                "no_warnings": True,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])
            with open(video_file, "rb") as f:
                bot.send_video(chat_id, f, caption="✅ Video tayyor!")

        elif call.data in ("get_music", "get_concert"):
            ydl_opts = {
                "format": "bestaudio[ext=m4a]/bestaudio/best",
                "outtmpl": f"{base_name}_short.%(ext)s",
                "quiet": True,
                "no_warnings": True,
                "postprocessors": [{
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "128",
                }],
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])

            song_name = recognize_song(short_audio)
            if song_name:
                bot.edit_message_text(
                    f"🎼 Topildi: {song_name}\n⏳ To'liq varianti yuklanmoqda...",
                    chat_id,
                    status.message_id,
                )
                download_full_song(song_name, full_base)
                target_audio = full_audio
                title = song_name
            else:
                target_audio = short_audio
                title = "🎵 Video audiosi"

            if call.data == "get_music":
                with open(target_audio, "rb") as f:
                    bot.send_audio(chat_id, f, title=title)
            else:
                make_concert(target_audio, concert_file)
                with open(concert_file, "rb") as f:
                    bot.send_audio(chat_id, f, title=f"🎸 {title} (Konsert)")

    except Exception as e:
        bot.send_message(chat_id, f"❌ Xatolik yuz berdi: {e}")
    finally:
        try:
            bot.delete_message(chat_id, status.message_id)
        except Exception:
            pass
        for path in (video_file, short_audio, full_audio, concert_file):
            if os.path.exists(path):
                os.remove(path)


print("🚀 Bot ishga tushdi...")
bot.infinity_polling(
    timeout=15,
    long_polling_timeout=15,
    skip_pending=True,
    restart_on_change=False,
)