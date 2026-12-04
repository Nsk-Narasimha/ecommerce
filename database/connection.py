import mysql.connector as SQLc

def DatabaseConnection():
    try:
        connection = SQLc.connect(
            host="localhost",
            user="root",
            password="Knsk10@@@@",
            database="ecommerce"
        )
        return connection
    except SQLc.Error as e:
        print(f"Error connecting to the database: {e}")
        return None