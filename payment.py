'''
This Python script creates the Razorpay order from the saved order items,
reuses the gateway order on retry and verifies the payment on 
server
'''
import os,re
import hmac
import secrets
import requests
from flask import request,session,abort,Blueprint,current_app
from werkzeug.exceptions import HTTPException
from database.connection import DatabaseConnection
checkout = Blueprint("checkout",__name__)
RAZORPAY_API = "https://api.razorpay.com/v1"
@checkout.errorhandler(HTTPException)
def checkout_error(error):
    return {'error':error.description},error.code
@checkout.errorhandler(requests.RequestException)
def razorpay_unavailable(error):
    current_app.logger.warning(
        "Razorpay request failed : %s",type(error).__name__
    )
    return {"error":"Razorpay is temporarily "
    "unavailable.Try later"},502
def razorpay_keys():
    key_id = os.getenv("RAZORPAY_KEY_ID","")
    key_secret = os.getenv("RAZORPAY_KEY_SECRET","")
    if not key_id.startswith("rzp_test") or not key_secret:
        abort(503,description="Configure the Razorpay Test Mode keys")
    return key_id,key_secret

def razorpay_request(method,path,data=None):
    response = requests.request(
        method,f"{RAZORPAY_API}{path}",
        json=data,auth=razorpay_keys(),
        timeout=(3,10),)
    response.raise_for_status()
    return response.json()

def checkout_user():
    user_id = session.get("id")
    if not user_id:
        abort(401,description="Sign in again to continue")
    expected = session.get("payment_token")
    submitted = request.headers.get("X-Checkout-Token","")
    if not expected or not secrets.compare_digest(
        expected.encode("utf-8"),submitted.encode("utf-8")
    ):
        abort(403,
              description="Refresh the Order Page and try again")
    return user_id

def lock_customer_order(cursor,order_id,user_id):
    cursor.execute(
        """SELECT STATUS,RAZORPAY_ORDER_ID,RAZORPAY_PAYMENT_ID,
        PAYMENT_AMOUNT_PAISE FROM ORDERS WHERE ORDERID = %s
        AND USERID = %s FOR UPDATE""",(order_id,user_id),
    )
    order= cursor.fetchone()
    if order is None:
        abort(404,description ="order not found")
    return order

def save_captured_payment(cursor,order_id,order,payment):
    if (
        payment.get('status') != "captured" or
        payment.get("order_id") != order["RAZORPAY_ORDER_ID"]
        or payment.get("amount") != order["PAYMENT_AMOUNT_PAISE"]
        or payment.get("currency") != "INR"
    ):
        abort(409,"Payment Capture could not be confirmed")
    cursor.execute(
        """
        UPDATE ORDERS SET RAZORPAY_PAYMENT_ID = %s,
        STATUS='PLACED' WHERE ORDERID = %s
        """,(payment["id"],order_id),)
@checkout.post("/orders/<int:order_id>/payment/start")
def start_payment(order_id):
    user_id = checkout_user()
    with DatabaseConnection() as connection:
        connection.start_transaction()
        with connection.cursor(dictionary=True,
                               buffered=True) as cursor:
            order = lock_customer_order(cursor,order_id,user_id)
            if order["RAZORPAY_PAYMENT_ID"]:
                return {"paid":True}
            if order["STATUS"] != "PENDING":
                abort(409,
                      description = "This order is \
                unavailable for payment")
            gateway_order_id = order["RAZORPAY_ORDER_ID"]
            amount = order["PAYMENT_AMOUNT_PAISE"]
            if gateway_order_id:
                #recover a captured payment if browser closed before verfctn
                payments = razorpay_request(
                    "GET",f"/orders/{gateway_order_id}/payments"
                )["items"]
                for payment in payments:
                    if payment["status"] == "captured":
                        save_captured_payment(cursor,order_id,order,
                                              payment)
                        connection.commit()
                        return {"paid":True}
                if any(payment['status'] == "authorized" 
                       for payment in payments):
                    abort(409,description="Payment is processing \
                    Check again shortly.")
            else:
                cursor.execute(
                    """SELECT SUM(SUBTOTAL) AS total
                    FROM ORDER_DETAILS WHERE ORDERID= %s
                    """,(order_id,)
                )
                total = cursor.fetchone()["total"]
                if total is None or total <= 0:
                    abort(409,description="This order has invalid total")
                amount = int(total*100)
                gateway_order = razorpay_request(
                    "POST","/orders",
                    {"amount":amount,
                     "currency":"INR",
                     "receipt":f"Shopzone-{order_id}",}
                )
                gateway_order_id = gateway_order["id"]
                cursor.execute(
                    """UPDATE ORDERS 
                    SET RAZORPAY_ORDER_ID = %s,
                    PAYMENT_AMOUNT_PAISE=%s
                    WHERE ORDERID = %s""",
                    (gateway_order_id,amount,order_id),
                )
            connection.commit()
        return {
            "paid":False,
            "key":razorpay_keys()[0],
            "razorpay_order_id":gateway_order_id,
            "amount":amount,
            "currency":"INR",}

@checkout.post("/orders/<int:order_id>/payment/verify")
def verify_payment(order_id):
    user_id = checkout_user()
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(400, description="Invalid payment response.")

    payment_id = payload.get("razorpay_payment_id")
    signature = payload.get("razorpay_signature")

    if (
        not isinstance(payment_id, str)
        or not re.fullmatch(r"pay_[A-Za-z0-9]+", payment_id)
        or not isinstance(signature, str)
        or not re.fullmatch(r"[0-9a-f]{64}", signature)
    ):
        abort(400, description="Invalid payment response.")

    with DatabaseConnection() as connection:
        connection.start_transaction()

        with connection.cursor(dictionary=True, buffered=True) as cursor:
            order = lock_customer_order(cursor, order_id, user_id)
            gateway_order_id = order["RAZORPAY_ORDER_ID"]

            if not gateway_order_id or payload.get("razorpay_order_id") != gateway_order_id:
                abort(400, description="The payment belongs to a different order.")

            _, key_secret = razorpay_keys()
            expected = hmac.new(
                key_secret.encode("utf-8"),
                f"{gateway_order_id}|{payment_id}".encode("utf-8"),
                "sha256",
            ).hexdigest()

            if not hmac.compare_digest(expected, signature):
                abort(400, description="Payment signature verification failed.")

            if order["RAZORPAY_PAYMENT_ID"] == payment_id:
                return {"paid": True}

            if order["RAZORPAY_PAYMENT_ID"]:
                abort(409, description="This order already has a recorded payment.")

            if order["STATUS"] != "PENDING":
                abort(409, description="This order is unavailable for payment.")

            payment = razorpay_request("GET", f"/payments/{payment_id}")
            if payment.get("id") != payment_id:
                abort(409, description="Razorpay returned a different payment.")

            if payment.get("status") == "authorized":
                abort(409, description="Payment is processing. Check again shortly.")

            save_captured_payment(cursor, order_id, order, payment)

        connection.commit()

    return {"paid": True}

           