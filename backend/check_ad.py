# -*- coding: utf-8 -*-
"""Живая проверка домена ДО включения входа через AD.

Запуск:  python check_ad.py <логин-или-почта> <пароль>

⚠️ Проверяйте РОВНО тем значением, которое человек будет вводить в форму
входа (обычно рабочую почту, например ivanov@medfarmu.ru) — необязательно
доменным логином (ivanov.i). Учётка в каталоге может называться иначе, чем
почта: скрипт сам находит настоящий логин по введённому значению (как это
делает форма входа), и только потом проверяет пароль.

Печатает, что вернул домен: ФИО, почту, группы и роль, которую портал выдаст
этому человеку. Ничего не меняет и не создаёт. Пока проверка не проходит —
AD_LOGIN_ENABLED включать нельзя, иначе в портал не войдёт никто.
"""
import sys


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    raw_login, password = sys.argv[1], sys.argv[2]

    from app.models.db import SessionLocal
    from app.services.ad_login import check_password, find_login, lookup_ad_user, portal_role_for, sso_config

    cfg = sso_config()
    print(f"Каталог: {cfg.ldap_url}, база: {cfg.ldap_base_dn}")
    if not cfg.ldap_configured:
        print("НЕ НАСТРОЕНО: заполните LDAP_URL, LDAP_BIND_USER, LDAP_BIND_PASSWORD в backend/.env")
        return 1

    username = find_login(raw_login)
    if not username:
        print(f"Логин по значению «{raw_login}» в каталоге не найден (искали по mail/userPrincipalName/sAMAccountName)")
        return 1
    print(f"Найден логин в каталоге: {username}")

    if not check_password(username, password):
        print("Пароль НЕ подошёл (или каталог недоступен) — смотрите журнал portal.ad")
        return 1
    print("Пароль принят доменом.")

    ad = lookup_ad_user(username)
    if ad is None:
        print("Учётная запись не найдена в каталоге сервисной учёткой — проверьте LDAP_BIND_USER")
        return 1

    db = SessionLocal()
    try:
        role = portal_role_for(ad, db)
    finally:
        db.close()

    print(f"ФИО:    {ad.full_name}")
    print(f"Почта:  {ad.email or 'НЕ УКАЗАНА — заявки создавать не сможет'}")
    print(f"Группы: {', '.join(sorted(ad.groups)) or 'нет'}")
    print(f"Роль в портале: {role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
