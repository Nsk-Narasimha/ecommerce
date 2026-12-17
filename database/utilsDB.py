from database.connection import DatabaseConnection
from hmac import compare_digest
from decimal import Decimal
from mysql.connector import IntegrityError, errorcode


class AuthQueries:
    @staticmethod
    def insertUserRecord(name, email, phone, password_hash):
        with DatabaseConnection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    insert into users(username, email,
                    phone, hashpassword, role, is_verified)
                    values(%s, %s, %s, %s, 'user', false)
                    """,
                    (name, email, phone, password_hash),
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
                    select userid as userid,
                           username as username,
                           email as email,
                           hashpassword as hashpassword,
                           role as role,
                           is_active as is_active,
                           is_verified as is_verified
                    from users
                    where email = %s
                    """,
                    (email,)
                )
                user = cursor.fetchone()
                return user

    @staticmethod
    def saveVerificationCode(user_id, code_hash):
        with DatabaseConnection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    update users
                    set otp_hash = %s,
                        otp_expires_at = utc_timestamp() + interval 10 minute,
                        otp_attempts = 0
                    where userid = %s
                      and role = 'user'
                      and is_active = true
                      and is_verified = false
                      and (
                          otp_expires_at is null
                          or otp_expires_at <= utc_timestamp()
                      )
                    """,
                    (code_hash, user_id)
                )
                saved = cursor.rowcount == 1
                connection.commit()
                return saved

    @staticmethod
    def verifyCode(user_id, code_hash):
        with DatabaseConnection() as connection:
            with connection.cursor(dictionary=True) as cursor:
                cursor.execute(
                    """
                    select otp_hash as otp_hash
                    from users
                    where userid = %s
                      and role = 'user'
                      and is_active = true
                      and is_verified = false
                      and otp_expires_at > utc_timestamp()
                      and otp_attempts < 5
                    for update
                    """,
                    (user_id,)
                )

                pending_user = cursor.fetchone()

                if pending_user is None:
                    return False

                verified = compare_digest(
                    pending_user['otp_hash'],
                    code_hash
                )

                if verified:
                    cursor.execute(
                        """
                        update users
                        set is_verified = true,
                            otp_hash = null,
                            otp_expires_at = null,
                            otp_attempts = 0
                        where userid = %s
                        """,
                        (user_id,)
                    )
                else:
                    cursor.execute(
                        """
                        update users
                        set otp_attempts = otp_attempts + 1
                        where userid = %s
                        """,
                        (user_id,)
                    )

                connection.commit()
                return verified


def get_active_products(category="", search=""):

    query = """
        select productid as id,
               productname as name,
               category as category,
               saleprice as price,
               coalesce(quantity, 0) as quantity,
               imgname as image_name,
               storedpath as image_path
        from products
        where is_active = true
    """

    params = []

    if category:
        query += " and trim(category) = %s"
        params.append(category)

    if search:
        query += " and lower(productname) like lower(%s)"
        params.append(f"%{search}%")

    query += " order by productid desc"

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
            cursor.execute(
                """
                select productid as id,
                       productname as name,
                       description as description,
                       category as category,
                       saleprice as price,
                       coalesce(quantity, 0) as quantity,
                       storedpath as image_path
                from products
                where productid = %s
                  and is_active = true
                limit 1
                """,
                (product_id,)
            )
            return cursor.fetchone()


def get_active_categories():
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True, buffered=True) as cursor:
            cursor.execute(
                """
                select distinct trim(category) as category
                from products
                where is_active = true
                  and category is not null
                  and trim(category) != ''
                order by category
                """
            )
            return cursor.fetchall()


def get_product_categories():
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                select distinct trim(category) as category
                from products
                where is_active = true
                  and trim(category) <> ''
                order by category
                """
            )
            return cursor.fetchall()


# Create functions for proceeding orders

def create_pending_order(user_id, cart, checkout_key):
    """Pending Orders"""
    with DatabaseConnection() as connection:
        connection.start_transaction()

        try:
            with connection.cursor(dictionary=True, buffered=True) as cursor:
                try:
                    cursor.execute(
                        """
                        insert into orders
                        (userid, status, checkout_key)
                        values (%s, 'pending', %s)
                        """,
                        (user_id, checkout_key)
                    )

                except IntegrityError as error:
                    if error.errno != errorcode.ER_DUP_ENTRY:
                        raise

                    connection.rollback()

                    cursor.execute(
                        """
                        select orderid
                        from orders
                        where checkout_key = %s
                          and userid = %s
                        """,
                        (checkout_key, user_id)
                    )

                    existing_order = cursor.fetchone()

                    if existing_order is None:
                        raise

                    return existing_order["ORDERID"]

                order_id = cursor.lastrowid

                for product_key, quantity in cart.items():
                    product_id = int(product_key)

                    cursor.execute(
                        """
                        select productname, saleprice, quantity
                        from products
                        where productid = %s
                          and is_active = true
                        """,
                        (product_id,)
                    )

                    product = cursor.fetchone()

                    if product is None or product['saleprice'] is None:
                        raise ValueError(
                            "A product in your cart is unavailable"
                        )

                    if not 1 <= quantity <= (product["QUANTITY"] or 0):
                        raise ValueError(
                            f"Check the available stock for {product['PRODUCTNAME']}"
                        )

                    price = Decimal(
                        str(product["SALEPRICE"])
                    ).quantize(Decimal("0.01"))

                    if price <= 0:
                        raise ValueError(
                            f"Check the price for {product['PRODUCTNAME']}"
                        )

                    cursor.execute(
                        """
                        insert into order_details
                        (orderid, productid, quantity, price)
                        values (%s, %s, %s, %s)
                        """,
                        (order_id, product_id, quantity, price)
                    )

                connection.commit()
                return order_id

        except Exception as e:
            connection.rollback()
            raise e


# Get customer orders

def get_customer_order(order_id, user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True, buffered=True) as cursor:
            cursor.execute(
                """
                select o.orderid as id,
                       o.status as status,
                       o.razorpay_payment_id as payment_id,
                       sum(d.subtotal) as total
                from orders as o
                join order_details as d on d.orderid = o.orderid
                where o.orderid = %s
                  and o.userid = %s
                group by o.orderid, o.status, o.razorpay_payment_id
                """,
                (order_id, user_id)
            )
            return cursor.fetchone()


def get_customer_orders(user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                select o.orderid as id,
                       o.status as status,
                       o.created_at as created_at,
                       o.razorpay_payment_id as payment_id,
                       coalesce(o.payment_amount_paise / 100,
                       sum(d.subtotal)) as total,
                       count(d.orderid) as item_count
                from orders as o
                left join order_details as d on d.orderid = o.orderid
                where o.userid = %s
                group by o.orderid, o.status, o.created_at,
                         o.razorpay_payment_id, o.payment_amount_paise
                order by o.orderid desc
                """,
                (user_id,)
            )
            return cursor.fetchall()


# Invoice related

def get_order_invoice_items(order_id, user_id):
    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute(
                """
                select p.productname as name,
                       d.quantity as quantity,
                       d.price as price,
                       d.subtotal as subtotal
                from order_details as d
                join products as p on p.productid = d.productid
                join orders as o on o.orderid = d.orderid
                where o.orderid = %s
                  and o.userid = %s
                  and o.razorpay_payment_id is not null
                """,
                (order_id, user_id)
            )
            return cursor.fetchall()