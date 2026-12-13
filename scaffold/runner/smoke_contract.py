"""Controlled smoke assertion: requested text lines, independent of LF/CRLF."""
def requested_lines(data:bytes)->bool:
    try:text=data.decode('utf-8')
    except UnicodeDecodeError:return False
    text=text.replace('\r\n','\n')
    if '\r' in text:return False
    if text.endswith('\n'):text=text[:-1]
    return text.split('\n')==['base','smoke']
