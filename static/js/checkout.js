const payButton = document.querySelector("#razorpay-pay");
const paymentMessage = document.querySelector("#payment-message");

async function postPayment(url, body = {}) {
    const response = await fetch(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-Checkout-Token": payButton.dataset.token,
        },
        body: JSON.stringify(body),
    });

    const result = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(result.error || "Payment request failed. Try again.");
    }
    return result;
}

payButton.addEventListener("click", async () => {
    payButton.disabled = true;
    paymentMessage.textContent = "Checking your order…";

    try {
        const order = await postPayment(payButton.dataset.startUrl);

        if (order.paid) {
            window.location.reload();
            return;
        }

        const razorpay = new Razorpay({
            key: order.key,
            order_id: order.razorpay_order_id,
            amount: order.amount,
            currency: order.currency,
            name: "ShopZone",
            description: "Test order payment",
            handler: async (payment) => {
                paymentMessage.textContent = "Verifying payment…";

                try {
                    await postPayment(payButton.dataset.verifyUrl, payment);
                    window.location.reload();
                } catch (error) {
                    paymentMessage.textContent = error.message;
                    payButton.disabled = false;
                }
            },
            modal: {
                ondismiss() {
                    paymentMessage.textContent =
                        "Checkout closed. Select Pay with Razorpay to continue.";
                    payButton.disabled = false;
                },
            },
        });

        razorpay.on("payment.failed", () => {
            paymentMessage.textContent =
                "Payment failed. Retry in Checkout or close it and try again.";
        });

        paymentMessage.textContent = "";
        razorpay.open();
    } catch (error) {
        paymentMessage.textContent = error.message;
        payButton.disabled = false;
    }
});