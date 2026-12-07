import random
from flask_mail import Message

def send_otp_email(email, app):
    otp = str(random.randint(100000, 999999))
    msg = Message('Your OTP Code', sender=app.config['MAIL_USERNAME'], recipients=[email])
    msg.body = f"Your OTP is {otp}. Don't share it with anyone."
    mail = app.extensions['mail']
    mail.send(msg)
    return otp
