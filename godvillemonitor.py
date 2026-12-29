# -*- coding: utf-8 -*-
"""
Монитор пранаконденсатора Годвилля.
Логинится (при необходимости), открывает газету и фиксирует разряды:
время, бог, заряд до разряда. Каждое событие сразу дописывается в CSV.
"""

import csv
import os
import time
from datetime import datetime
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import (
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)

# ===== НАСТРОЙКИ =====
try:
    from account_data import EMAIL, PASSWORD
except ImportError:
    EMAIL = ""
    PASSWORD = ""
    print("account_data.py не найден — будет предложен ручной вход.")

try:
    BASE_DIR = Path(__file__).resolve().parent
except NameError:
    BASE_DIR = Path.cwd()

URL = "https://godville.net/news"      # газета
LOGIN_URL = "https://godville.net/login"
POLL_INTERVAL = 1.0     # как часто читаем DOM, сек
NICK_WAIT = 10          # сколько секунд ждём ник после падения заряда
DEDUP_WINDOW = 8        # окно склейки "сообщение" и "падение" одного разряда
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
CSV_PATH = DATA_DIR / "discharges.csv"
PROFILE_DIR = str(DATA_DIR / "gv_chrome_profile") 
FIELDS = ["время", "бог", "заряд до разряда, %"]


def make_driver():
    opts = Options()
    opts.add_argument(f"--user-data-dir={PROFILE_DIR}")
    opts.add_argument("--disable-background-timer-throttling")
    opts.add_argument("--disable-backgrounding-occluded-windows")
    opts.add_argument("--disable-renderer-backgrounding")
    return webdriver.Chrome(options=opts)


# ===== ЛОГИН =====

def find_first(driver, locators, timeout=10):
    """Пробует локаторы по очереди, возвращает первый видимый элемент."""
    end = time.monotonic() + timeout
    while True:
        for by, value in locators:
            try:
                el = driver.find_element(by, value)
                if el.is_displayed():
                    return el
            except (NoSuchElementException, StaleElementReferenceException):
                pass
        if time.monotonic() >= end:
            raise NoSuchElementException(f"Не найден ни один локатор: {locators}")
        time.sleep(0.3)


def logged_in(driver):
    """На странице залогиненного пользователя есть ссылка 'выход'."""
    return bool(driver.find_elements(By.CSS_SELECTOR, "a[href*='logout']"))


def captcha_present(driver):
    if driver.find_elements(By.CSS_SELECTOR, "iframe[src*='trycap']"):
        return True
    return bool(driver.find_elements(By.XPATH, "//*[contains(text(), 'Я живой')]"))


def wait_until_logged_in(driver, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if logged_in(driver):
            return True
        time.sleep(1)
    return False


def ensure_login(driver):
    """Открывает газету; если сессии нет — логинится."""
    driver.get(URL)
    time.sleep(1)  # дать сайту перенаправить на /login, если сессии нет
    if logged_in(driver):
        print("Сессия из профиля активна — логин не нужен.")
        return

    if "/login" not in driver.current_url:
        driver.get(LOGIN_URL)

    if not EMAIL or not PASSWORD:
        print("EMAIL/PASSWORD пустые — войди вручную в браузере (жду до 5 минут).")
        if not wait_until_logged_in(driver, 300):
            raise SystemExit("Вход не выполнен.")
        driver.get(URL)
        return

    user = find_first(driver, [
        (By.NAME, "username"),
        (By.ID, "username"),
        (By.CSS_SELECTOR, "input[type='email']"),
        (By.CSS_SELECTOR, "input[type='text']"),
    ])
    pwd = find_first(driver, [
        (By.NAME, "password"),
        (By.ID, "password"),
        (By.CSS_SELECTOR, "input[type='password']"),
    ])
    user.clear()
    user.send_keys(EMAIL)
    pwd.clear()
    pwd.send_keys(PASSWORD)

    # "Запомнить меня"
    for cb in driver.find_elements(By.CSS_SELECTOR, "input[type='checkbox']"):
        try:
            if not cb.is_selected():
                cb.click()
        except WebDriverException:
            pass

    # Отправка формы
    try:
        btn = find_first(driver, [
            (By.CSS_SELECTOR, "input[type='submit']"),
            (By.CSS_SELECTOR, "button[type='submit']"),
            (By.XPATH, "//button[contains(., 'Войти')]"),
        ], timeout=3)
        btn.click()
    except NoSuchElementException:
        pwd.submit()

    # Ждём результат; при капче — пауза на ручное решение
    deadline = time.monotonic() + 20
    captcha_notified = False
    while time.monotonic() < deadline:
        if logged_in(driver):
            print("Вход выполнен.")
            driver.get(URL)
            return
        if captcha_present(driver) and not captcha_notified:
            print("Капча 'Я живой': реши её вручную в окне браузера, программа подождёт.")
            captcha_notified = True
            deadline = time.monotonic() + 300
        time.sleep(1)

    print("Автологин не удался — проверь EMAIL/PASSWORD. Можно войти вручную, жду 5 минут.")
    if not wait_until_logged_in(driver, 300):
        raise SystemExit("Вход не выполнен.")
    driver.get(URL)


# ===== ЧТЕНИЕ СОСТОЯНИЯ И ЗАПИСЬ =====

def read_state(driver):
    """(заряд %, ник из сообщения или None); (None, None) если блок не найден."""
    for _ in range(3):
        try:
            charge = int(driver.find_element(By.ID, "gpc_val").text.strip().rstrip("%"))
            err = driver.find_element(By.ID, "gpc_err")
            links = err.find_elements(By.TAG_NAME, "a")
            nick = links[0].text.strip() if links else None
            return charge, (nick or None)
        except StaleElementReferenceException:
            time.sleep(0.2)
        except (NoSuchElementException, ValueError):
            return None, None
    return None, None


def record(row):
    new = not os.path.exists(CSV_PATH)
    with open(CSV_PATH, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if new:
            w.writerow(FIELDS)
        w.writerow(row)
    print(f"[РАЗРЯД] {row[0]}  {row[1]}  {row[2]}%")


# ===== ОСНОВНОЙ ЦИКЛ =====

def main():
    driver = make_driver()
    pending = None      # разряд без ника: {"charge", "wall", "deadline"}
    last_event = None   # {"t", "nick", "source"} — защита от дублей

    def flush(charge, nick, source, when=None):
        nonlocal last_event
        when = when or datetime.now()
        record([when.strftime("%Y-%m-%d %H:%M:%S"), nick, charge])
        last_event = {"t": time.monotonic(), "nick": nick, "source": source}

    try:
        ensure_login(driver)
        print("Ждём появления конденсатора...")
        WebDriverWait(driver, 600).until(
            EC.presence_of_element_located((By.ID, "gpc_val"))
        )

        last_charge, last_msg_nick = read_state(driver)
        misses = 0
        print("Мониторинг запущен. Ctrl+C — остановка.")

        while True:
            charge, msg_nick = read_state(driver)
            now = time.monotonic()

            if charge is None:
                misses += 1
                if misses >= 60:  # ~минута без данных — возможно, сессия слетела
                    ensure_login(driver)
                    last_charge = None  # не сравниваем через разрыв — иначе ложный "разряд"
                    misses = 0
            else:
                misses = 0

            if charge is not None:
                # 1) Падение заряда = разряд
                if last_charge is not None and charge < last_charge:
                    duplicate = (
                        last_event
                        and last_event["source"] == "message"
                        and now - last_event["t"] < DEDUP_WINDOW
                        and last_event["nick"] == msg_nick
                    )
                    if not duplicate:
                        if pending:
                            flush(pending["charge"], "?", "drop", pending["wall"])
                        pending = {
                            "charge": last_charge,
                            "wall": datetime.now(),
                            "deadline": now + NICK_WAIT,
                        }
                        print(f"[падение] {last_charge}% -> {charge}%, ждём ник...")

                # 2) Сообщение даёт ник ожидающему разряду
                if pending and msg_nick:
                    flush(pending["charge"], msg_nick, "drop", pending["wall"])
                    pending = None

                # 3) Запасной триггер: новое сообщение, а падение пропустили
                if (
                    msg_nick
                    and msg_nick != last_msg_nick
                    and pending is None
                    and (last_event is None or now - last_event["t"] > DEDUP_WINDOW)
                ):
                    flush(last_charge if last_charge is not None else "?",
                          msg_nick, "message")

                last_charge = charge

            # 4) Ник так и не появился
            if pending and now > pending["deadline"]:
                flush(pending["charge"], "?", "drop", pending["wall"])
                pending = None

            last_msg_nick = msg_nick
            time.sleep(POLL_INTERVAL)

    except TimeoutException:
        print("Конденсатор не появился за 10 минут. Выход.")
    except KeyboardInterrupt:
        if pending:
            flush(pending["charge"], "?", "drop", pending["wall"])
        print(f"Остановлено. Данные в {CSV_PATH}")
    except WebDriverException:
        if pending:
            flush(pending["charge"], "?", "drop", pending["wall"])
        print(f"Браузер закрыт/недоступен. Данные сохранены в {CSV_PATH}")
    finally:
        try:
            driver.quit()
        except WebDriverException:
            pass


if __name__ == "__main__":
    main()