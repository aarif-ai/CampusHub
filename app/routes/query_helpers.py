"""Form handling shared by the student and Organizer sides of a query thread."""
from flask import flash, redirect, request
from flask_login import current_user

from app.services import queries as query_service
from app.services.errors import ServiceError


def reply(query, back: str):
    try:
        resolve_after = request.form.get("resolve") == "1" and current_user.role == "organizer"
        query_service.post_message(query, current_user, request.form.get("body"),
                                   request.files.get("attachment"), resolve_after=resolve_after)
        flash("Reply sent and the query marked resolved." if resolve_after else "Message sent.",
              "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(back)


def resolve(query, back: str):
    try:
        query_service.resolve(query, current_user)
        flash("Marked as resolved. A new reply reopens it.", "success")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(back)


def report(query, back: str):
    try:
        query_service.report(query, current_user, request.form.get("reason"))
        flash("Reported to the Department. They can read the whole conversation.", "info")
    except ServiceError as exc:
        flash(exc.message, "danger")
    return redirect(back)
