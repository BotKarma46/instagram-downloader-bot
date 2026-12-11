import os
import re
import shutil
import asyncio
import logging


from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import Message, FSInputFile, InputMediaPhoto, InputMediaVideo

from downloader import download_instagram


load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

if not TOKEN:
    raise ValueError(
        "Токен не найден! Проверьте файл .env и переменную BOT_TOKEN.")

logging.basicConfig(level=logging.INFO)
bot = Bot(token=TOKEN)
dp = Dispatcher()

URL_RE = re.compile(r"https?://\S*instagram\.com\S*")


@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "Привет! Отправь мне ссылку на пост, Reels или сторис из Instagram, и я скачаю медиа."
    )


@dp.message(F.text.contains("instagram.com"))
async def handle_instagram_link(message: Message):
    match = URL_RE.search(message.text)
    if not match:
        await message.answer("Не нашёл ссылку на Instagram в сообщении.")
        return

    url = match.group(0)
    status_msg = await message.answer("⏳ Скачиваю контент, подождите...")
    files = []

    try:
        files = await asyncio.to_thread(download_instagram, url, message.from_user.id)

        if len(files) == 1:
            file_path = files[0]
            input_file = FSInputFile(file_path)
            if file_path.lower().endswith(".mp4"):
                await message.answer_video(input_file)
            else:
                await message.answer_photo(input_file)
        else:
            for i in range(0, len(files), 10):
                media_group = []
                for file_path in files[i:i + 10]:
                    input_file = FSInputFile(file_path)
                    if file_path.lower().endswith(".mp4"):
                        media_group.append(InputMediaVideo(media=input_file))
                    else:
                        media_group.append(InputMediaPhoto(media=input_file))
                await message.answer_media_group(media_group)

        await status_msg.delete()

    except Exception as e:
        logging.exception("Download failed")
        await status_msg.edit_text(f"❌ Ошибка при скачивании:\n{e}")

    finally:
        if files:
            folder = os.path.dirname(files[0])
            shutil.rmtree(folder, ignore_errors=True)


async def main():
    os.makedirs("downloads", exist_ok=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
