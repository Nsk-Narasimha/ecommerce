from database.connection import DatabaseConnection
from hmac import compare_digest 
#hmac module is to generate and verify keyed-hash
#message authentication codes..

from decimal import Decimal
from mysql.connector import IntegrityError, errorcode

class AuthQueries:
    @staticmethod
    def insertUserRecord(name,email,phone,password_hash):
        with DatabaseConnection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO USERS(USERNAME,EMAIL,
                    PHONE,HASHPASSWORD,ROLE,IS_VERIFIED)
                    VALUES(%s,%s,%s,%s,"USER",FALSE)
                    """,(name,email,phone,password_hash),                    
                )
                user_id = cursor.lastrowid
            connection.commit()
            return user_id
    
    @staticmethod
    def getUserData(email):
        with DatabaseConnection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                    """
                    SELECT USERID AS userid,
                        USERNAME AS username,
                        EMAIL AS email,
                        HASHPASSWORD AS hashpassword,
                        ROLE AS role,
                        IS_ACTIVE AS is_active,
                        IS_VERIFIED AS is_verified
                    FROM USERS
                    WHERE EMAIL = %s
                    """,
                    (email,)
                )

                user = cursor.fetchone()
                return user

    @staticmethod
    def saveVerificationCode(user_id,code_hash):
        with DatabaseConnection() as connection:
            #This query generates and stores a new otp for user
            #while preventing them from requesting new codes
            #too quickly
            with connection.cursor() as cursor:
                cursor.execute(
    """
    UPDATE USERS
    SET OTP_HASH = %s,
        OTP_EXPIRES_AT = UTC_TIMESTAMP() + INTERVAL 10 MINUTE,
        OTP_ATTEMPTS = 0
    WHERE USERID = %s
      AND ROLE = 'USER'
      AND IS_ACTIVE = TRUE
      AND IS_VERIFIED = FALSE
      AND (
          OTP_EXPIRES_AT IS NULL
          OR OTP_EXPIRES_AT <= UTC_TIMESTAMP()
      )
    """,
    (code_hash, user_id)
)
                saved = cursor.rowcount == 1
                connection.commit()
                return saved
    @staticmethod
    #Email OTP Verification after Registration
    #Finds an Eligble user
    #Locks the user row during the verification
    #     #Compares the hashes
    #Saves the result
    def verifyCode(user_id,code_hash):
        with DatabaseConnection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                        """SELECT OTP_HASH AS otp_hash FROM USERS
                        WHERE USERID = %s AND ROLE = 'USER'
                        AND IS_ACTIVE = TRUE
                        AND IS_VERIFIED = FALSE
                        AND OTP_EXPIRES_AT> UTC_TIMESTAMP()
                        AND OTP_ATTEMPTS < 5 FOR UPDATE
                        """,(user_id,),
                    )
                pending_user = cursor.fetchone()
                if pending_user is None:
                    return False
                verified = compare_digest(pending_user['otp_hash'],
                                              code_hash)
                if verified:
                    cursor.execute(
                            """UPDATE USERS SET IS_VERIFIED = TRUE,
                            OTP_HASH=NULL,
                            OTP_EXPIRES_AT=NULL,
                            OTP_ATTEMPTS=0
                            WHERE USERID = %s""",(user_id,),
                        )
                else:
                    cursor.execute(
                            """UPDATE USERS SET OTP_ATTEMPTS=
                            OTP_ATTEMPTS+1
                            WHERE USERID = %s""",(user_id,),
                        )
                connection.commit()
                return verified


def get_active_products(category="", search=""):

    query = """
        SELECT productid AS id,
               PRODUCTNAME AS name,
               category AS category,
               saleprice AS price,
               COALESCE(quantity, 0) AS quantity,
               imgname AS image_name,
               storedpath AS image_path
        FROM products
        WHERE is_active = TRUE
    """

    params = []

    if category:
        query += " AND TRIM(category) = %s"
        params.append(category)

    if search:
        query += " AND LOWER(PRODUCTNAME) LIKE LOWER(%s)"
        params.append(f"%{search}%")

    query += " ORDER BY productid DESC"

    print("\n========== SQL DEBUG ==========")
    print("QUERY:", repr(query))
    print("PARAMS:", params)
    print("PLACEHOLDER COUNT:", query.count("%s"))
    print("PARAMETER COUNT:", len(params))
    print("================================\n")

    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(query, tuple(params))
            return cursor.fetchall()


def get_product_by_id(product_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("""select productid as id,
            productname as name,
            description as description,
            category as category,
            SALEPRICE AS price,
            coalesce(quantity,0) as quantity,
            storedpath as image_path from products
            where productid=%s and is_active=True limit 1
            """,
            (product_id,),)
            return cursor.fetchone()


def get_active_categories():
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True, buffered=True) as cursor:
            cursor.execute(
                """
                SELECT DISTINCT TRIM(CATEGORY) AS category
                FROM PRODUCTS
                WHERE IS_ACTIVE = TRUE
                  AND CATEGORY IS NOT NULL
                  AND TRIM(CATEGORY) != ''
                ORDER BY category
                """
            )
            return cursor.fetchall()

def get_product_categories():
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            #Fetches unique alphabetical list of non-empty
            #product categories
            cursor.execute(
                """SELECT DISTINCT TRIM(CATEGORY) AS category
                FROM PRODUCTS
                WHERE IS_ACTIVE = TRUE
                AND TRIM(CATEGORY) <> ''
                ORDER BY category"""
            )
            return cursor.fetchall()


#Create functions for proceeding orders
def create_pending_order(user_id,cart,checkout_key):
    """Pending Orders"""
    with DatabaseConnection() as connection:
        connection.start_transaction()
        try:
            with connection.cursor(dictionary=True,
                                   buffered=True)as cursor:
                try:
                    cursor.execute(
                        """INSERT INTO ORDERS
                        (USERID,STATUS,CHECKOUT_KEY)
                        VALUES (%s,'PENDING',%s)""",
                        (user_id,checkout_key),)
                except IntegrityError as error:
                    if error.errno != errorcode.ER_DUP_ENTRY:
                        raise
                    connection.rollback()
                    cursor.execute(
                        """SELECT ORDERID FROM ORDERS
                        WHERE CHECKOUT_KEY = %s AND USERID = %s
                        """,
                        (checkout_key,user_id,)
                    )
                    existing_order = cursor.fetchone()
                    if existing_order is None:
                        raise
                    return existing_order["ORDERID"]
                order_id = cursor.lastrowid
                for product_key,quantity in cart.items():
                    product_id = int(product_key)
                    cursor.execute(
                        """SELECT PRODUCTNAME,SALEPRICE,
                        QUANTITY FROM PRODUCTS WHERE
                        PRODUCTID = %s AND IS_ACTIVE = TRUE
                        """,(product_id,)
                    )
                    product = cursor.fetchone()
                    if product is None or product['SALEPRICE'] is None:
                        raise ValueError("A product in your cart is unavailable")
                    if not 1 <= quantity <= (product["QUANTITY"] or 0):
                        raise ValueError(
                            f"Check the available stock for \
                            {product["PRODUCTNAME"]}"
                        )
                    price = Decimal(str(product["SALEPRICE"])).quantize(
                        Decimal("0.01")
                    )
                    if price <= 0:
                        raise ValueError(
                            f"Check the price for {product['PRODUCTNAME']}"
                        )
                    cursor.execute(
                        """INSERT INTO ORDER_DETAILS
                        (ORDERID,PRODUCTID,QUANTITY,PRICE)
                        VALUES (%s,%s,%s,%s)""",
                        (order_id,product_id,quantity,price)
                    )
                connection.commit()
                return order_id
        except Exception as e:
            connection.rollback()
            raise e
 #Get customer orders
def get_customer_order(order_id,user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True,
                               buffered=True)as cursor:
            cursor.execute(
                """SELECT o.ORDERID as id,o.STATUS AS status,
                o.RAZORPAY_PAYMENT_ID AS payment_id,
                SUM(d.SUBTOTAL) AS total
                FROM ORDERS AS o
                JOIN ORDER_DETAILS AS d ON d.ORDERID=o.ORDERID
                WHERE o.ORDERID = %s AND o.USERID = %s
                GROUP BY o.ORDERID,o.STATUS,o.RAZORPAY_PAYMENT_ID""",(order_id,user_id),
            )
            return cursor.fetchone()

def get_customer_orders(user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """SELECT o.ORDERID as id,o.STATUS as status,
                o.created_at as created_at,
                o.razorpay_payment_id as payment_id,
                COALESCE(o.payment_amount_paise / 100,
                SUM(d.subtotal)) as total,
                count(d.orderid) as item_count
                from orders as o
                left join order_details as d on d.orderid
                =o.orderid where o.userid = %s
                group by o.orderid,o.status,o.created_at,
                o.razorpay_payment_id,o.payment_amount_paise
                order by o.orderid desc""",
                (user_id,),
            )
            return cursor.fetchall()
#Invoice related
def get_order_invoice_items(order_id,user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """SELECT p.productname as name,d.quantity as 
                quantity,d.price as price,d.subtotal as subtotal
                from order_details as d
                join products as p on p.productid = d.productid
                join orders as o on o.orderid = d.orderid
                where o.orderid = %s and o.userid = %s
                and o.razorpay_payment_id is not null""",
                (order_id,user_id),
            )
            return cursor.fetchall()