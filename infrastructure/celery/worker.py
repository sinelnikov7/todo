import asyncio

from celery import Celery

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import dotenv


celery = Celery('server', broker='pyamqp://admin:admin123@localhost:5672//')
celery.autodiscover_tasks(['infrastructure.celery'])

dotenv.load_dotenv()
SECRET = os.environ.get('SECRET')
EMAIL_SENDER = os.environ.get('EMAIL_SENDER')
EMAIL_PASSWORD = os.environ.get('EMAIL_PASSWORD')
HOST = os.environ.get('HOST')

# Отправка кода на почту при регистрации
#@celery.task
def send_code(email, name, surname, number):
    email_sender = EMAIL_SENDER
    email_password = EMAIL_PASSWORD
    email_getter = email
    smtp_server = smtplib.SMTP('smtp.yandex.ru', 587)
    smtp_server.starttls()
    msg = MIMEMultipart()
    msg.attach(MIMEText(
        f"Здравствуйте, {name} {surname}!\nКод подтверждения регистрации на сайте ToDo: {number}\nСсылка на сайт: {HOST}"))
    msg["From"] = email_sender
    msg["To"] = email_getter
    msg["Subject"] = "Код подтверждения регистрации на сайте ToDo"
    smtp_server.login(email_sender, email_password)
    smtp_server.sendmail(email_sender, email_getter, msg.as_string())
    smtp_server.quit()

def send_code_staff(email, name, surname):
    """Уведомить сотрудника о создании учётной записи."""
    if os.environ.get("TODO_PREVIEW"):
        return
    email_sender = EMAIL_SENDER
    email_password = EMAIL_PASSWORD
    email_getter = email
    smtp_server = smtplib.SMTP('smtp.yandex.ru', 587)
    smtp_server.starttls()
    msg = MIMEMultipart()
    msg.attach(MIMEText(
        f"Здравствуйте, {name} {surname}!\nАдминистратор создал для вас аккаунт в ToDo.\n"
        f"Ваш логин: {email}\nПароль получите у администратора.\nСсылка на сайт: {HOST}"))
    msg["From"] = email_sender
    msg["To"] = email_getter
    msg["Subject"] = "Для вас создан аккаунт в ToDo"
    smtp_server.login(email_sender, email_password)
    smtp_server.sendmail(email_sender, email_getter, msg.as_string())
    smtp_server.quit()
