import asyncio
import logging
import os
from pathlib import Path

from maxapi import Bot, Dispatcher
from maxapi.types import BotStarted, InputMedia, MessageCallback, MessageCreated
from maxapi.types.attachments.buttons import CallbackButton
from maxapi.utils.inline_keyboard import InlineKeyboardBuilder
from maxapi.context import MemoryContext, StatesGroup, State

# Токен бота берётся из переменной окружения MAX_BOT_TOKEN
TOKEN = os.environ.get("MAX_BOT_TOKEN", "")
if not TOKEN:
    raise RuntimeError("Не задана переменная окружения MAX_BOT_TOKEN")
# Твой ID в MAX для получения заявок
ADMIN_ID = int(os.environ.get("ADMIN_ID", "119524143"))

LOGO = Path(__file__).with_name("logo.jpg")

GREETING = (
    "Здравствуйте!\n\n"
    "Вы находитесь в сервисе личного общения с экспертами агентства недвижимости "
    "«Родня». Мы создали этот канал прямой связи, чтобы вы могли получить ответ на "
    "свой вопрос от профильного специалиста, а не искали общие советы в интернете.\n\n"
    "Чтобы мы могли вам помочь, пожалуйста, ответьте на три вопроса:\n"
    "1. Как вас зовут?\n"
    "2. Какой у вас вопрос или ситуация? (кратко опишите)\n"
    "3. На какой номер телефона или мессенджер отправить ответ?\n\n"
    "Мы передадим ваш запрос специалисту. Никакого спама — только ответ по существу."
)

logging.basicConfig(level=logging.INFO)

bot = Bot(token=TOKEN)
dp = Dispatcher()


# Шаги анкеты
class Form(StatesGroup):
    waiting_name = State()
    waiting_question = State()
    waiting_phone = State()


# Приветствие: сначала картинка, затем текст, затем первый вопрос
async def send_greeting(chat_id: int | None = None, user_id: int | None = None) -> None:
    target = {"chat_id": chat_id} if chat_id else {"user_id": user_id}
    if LOGO.exists():
        await bot.send_message(**target, attachments=[InputMedia(str(LOGO))])
    await bot.send_message(**target, text=GREETING)
    await bot.send_message(**target, text="Как вас зовут?")


# 1. Пользователь впервые зашёл в бота и нажал «Начать»
@dp.bot_started()
async def on_start(event: BotStarted, context: MemoryContext):
    await context.set_state(Form.waiting_name)
    await send_greeting(event.chat_id)


# Обработка всех сообщений
@dp.message_created()
async def handle_messages(event: MessageCreated, context: MemoryContext):
    body = event.message.body
    text = (body.text if body else "") or ""
    current_state = await context.get_state()

    # Если диалог ещё не начат или пользователь ввёл /start
    if current_state is None or text.strip().lower() == "/start":
        await context.set_state(Form.waiting_name)
        await send_greeting(event.message.recipient.chat_id)
        return

    # 2. Получаем имя -> спрашиваем вопрос
    if current_state == Form.waiting_name:
        if len(text.strip()) < 2:
            await event.message.answer(
                "Вы написали не имя. Введите, пожалуйста, имя."
            )
            return
        await context.update_data(name=text)
        await context.set_state(Form.waiting_question)
        await event.message.answer("Какой у вас вопрос?")
        return

    # 3. Получаем вопрос -> спрашиваем номер телефона
    if current_state == Form.waiting_question:
        if len(text.strip()) <= 3:
            await event.message.answer(
                "Вы не написали свой вопрос. Напишите его, пожалуйста, повторно."
            )
            return
        await context.update_data(question=text)
        await context.set_state(Form.waiting_phone)
        await event.message.answer("На какой номер отправить ответ?")
        return

    # 4. Получаем номер -> благодарим пользователя и отправляем заявку тебе
    if current_state == Form.waiting_phone:
        if not 6 <= sum(ch.isdigit() for ch in text) <= 16:
            await event.message.answer(
                "Вы ввели некорректный номер. Введите номер повторно."
            )
            return
        data = await context.get_data()
        name = data.get("name", "Не указано")
        question = data.get("question", "Не указан")
        phone = text

        # Отвечаем пользователю с кнопкой «Начать заново»
        restart_kb = InlineKeyboardBuilder()
        restart_kb.add(CallbackButton(text="Начать заново", payload="restart"))
        await event.message.answer(
            "Спасибо за обращение!\nМы ответим вам в ближайшее время.",
            attachments=[restart_kb.as_markup()],
        )

        # Формируем и отправляем заявку тебе в MAX
        admin_text = (
            "📩 Новая заявка из бота!\n\n"
            f"👤 Имя: {name}\n"
            f"❓ Вопрос: {question}\n"
            f"📞 Номер для ответа: {phone}"
        )
        await bot.send_message(user_id=ADMIN_ID, text=admin_text)

        # Сбрасываем состояние: заново начать можно кнопкой «Начать заново» или новым сообщением
        await context.clear()


# Кнопка «Начать заново» под сообщением «Спасибо за обращение!»
@dp.message_callback()
async def on_restart(event: MessageCallback, context: MemoryContext):
    logging.info("callback payload=%r", event.callback.payload)
    try:
        await event.ack()
    except Exception as e:
        logging.error(f"Не удалось ответить на callback: {e}")
    if event.callback.payload and event.callback.payload != "restart":
        return
    await context.clear()
    await context.set_state(Form.waiting_name)
    chat_id, user_id = event.get_ids()
    await send_greeting(chat_id=chat_id, user_id=user_id)


async def main():
    await bot.delete_webhook()
    while True:
        try:
            await dp.start_polling(bot)
        except Exception as e:
            logging.error(f"Ошибка соединения: {e}. Перезапуск через 5 секунд...")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
