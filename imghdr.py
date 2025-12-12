# Minimal replacement for deprecated imghdr (Python 3.13)
import mimetypes

def what(file, h=None):
    """Guess basic image type (png, jpeg, gif, etc.)"""
    if isinstance(file, str):
        mime = mimetypes.guess_type(file)[0]
        if mime and mime.startswith("image/"):
            return mime.split("/")[-1]
    return None
