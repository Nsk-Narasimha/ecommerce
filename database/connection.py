import os
from urllib.parse import unquote, urlsplit

import mysql.connector


def DatabaseConnection():
    database_url = os.getenv("DATABASE_URL")

    if database_url:
        db = urlsplit(database_url)
        return mysql.connector.connect(
            host=db.hostname,
            port=db.port or 3306,
            user=unquote(db.username or ""),
            password=unquote(db.password or ""),
            database=unquote(db.path.lstrip("/")),
        )

    if "DB_HOST" in os.environ:
        return mysql.connector.connect(
            host=os.environ["DB_HOST"],
            port=int(os.getenv("DB_PORT", "3306")),
            user=os.environ["DB_USER"],
            password=os.environ["DB_PASSWORD"],
            database=os.environ["DB_NAME"],
        )

    return mysql.connector.connect(
        host=os.environ["MYSQLHOST"],
        user=os.environ["MYSQLUSER"],
        password=os.environ["MYSQLPASSWORD"],
        database=os.environ["MYSQL_DATABASE"],
    )