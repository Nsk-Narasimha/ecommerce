
import secrets

from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for
)

from mysql.connector import IntegrityError, errorcode
from database.connection import DatabaseConnection


admin = Blueprint("admin", __name__, url_prefix="/admin")


# Admin authentication and CSRF protection
@admin.before_request
def require_admin():

    user_id = session.get("id")

    if not user_id:
        return redirect(url_for("login"))

    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:

            cursor.execute(
                """
                select
                    userid as id,
                    username as name,
                    email,
                    phone
                from users
                where userid = %s
                  and role = 'admin'
                  and is_active = true
                  and is_verified = true
                """,
                (user_id,)
            )

            # Store admin details for this request
            g.admin_user = cursor.fetchone()

    if g.admin_user is None:
        abort(403)

    # Validate CSRF token for POST requests
    if request.method == "POST":

        expected = session.get("admin_csrf", "")
        submitted = request.form.get("csrf_token", "")

        if not expected or not secrets.compare_digest(
            expected,
            submitted
        ):
            abort(
                400,
                description="Reload the dashboard and try again"
            )


# Admin dashboard
@admin.get("/dashboard")
def dashboard():

    if "admin_csrf" not in session:
        session["admin_csrf"] = secrets.token_urlsafe(32)

    with DatabaseConnection() as connection:
        with connection.cursor(dictionary=True) as cursor:

            cursor.execute(
                "select name from categories order by name"
            )

            categories = cursor.fetchall()

    return render_template(
        "admin/dashboard.html",
        profile=g.admin_user,
        csrf_token=session["admin_csrf"],
        categories=categories
    )


# Add category
@admin.post("/categories")
def add_category():

    name = request.form.get("category_name", "").strip()

    if not name or len(name) > 50:

        flash(
            "Enter a category name up to 50 characters",
            "warning"
        )

        return redirect(url_for("admin.dashboard"))

    try:

        with DatabaseConnection() as connection:
            with connection.cursor() as cursor:

                cursor.execute(
                    """
                    insert into categories (name)
                    values (%s)
                    """,
                    (name,)
                )

            connection.commit()

    except IntegrityError as error:

        if error.errno != errorcode.ER_DUP_ENTRY:
            raise

        flash(
            "That category already exists.",
            "warning"
        )

    else:

        flash(
            f"Category added: {name}",
            "success"
        )

    return redirect(url_for("admin.dashboard"))


# Update admin profile
@admin.post("/profile")
def update_profile():

    name = request.form.get("name", "").strip()
    phone = request.form.get("phone", "").strip()

    if not name or len(name) > 50 or len(phone) > 20:

        flash(
            "Enter a valid name up to 50 characters "
            "and phone number up to 20 characters.",
            "warning"
        )

        return redirect(url_for("admin.dashboard"))

    with DatabaseConnection() as connection:
        with connection.cursor() as cursor:

            cursor.execute(
                """
                update users
                set username = %s,
                    phone = %s
                where userid = %s
                  and role = 'admin'
                  and is_active = true
                  and is_verified = true
                """,
                (
                    name,
                    phone or None,
                    g.admin_user["id"]
                )
            )

        connection.commit()

    session["name"] = name

    flash(
        "Profile updated successfully.",
        "success"
    )

    return redirect(url_for("admin.dashboard"))
